"""Fleet CSP: handwritten MRV/forward checking and min-conflicts."""
from collections import defaultdict
from dataclasses import asdict,dataclass
from random import Random
from time import perf_counter
from .instance import META,RULES,SETTINGS,VEHICLES

SLOT_BUDGET=360.0

@dataclass(frozen=True)
class Parcel:
    id:str
    stop:int
    kind:str
    window_start:int
    window_end:int
    units:int=1

    def to_dict(self):
        return asdict(self)


def make_parcels(count=None,seed=6716):
    count=SETTINGS['parcels_per_day'] if count is None else count
    if not 1<=count<=250:
        raise ValueError('Parcel count must be between 1 and 250.')
    rng=Random(seed)
    parcels=[]
    # Generate parcel windows around rotating candidate load slots. Daily loads
    # are clustered at a stop; actual feasibility is still checked by the solver.
    groups=[(slot,vehicle) for slot in range(SETTINGS['horizon_slots']) for vehicle in range(len(VEHICLES))
            if (vehicle in ((2,3) if slot%2 else (0,1)))]
    for index in range(count):
        slot,vehicle=groups[index%len(groups)]
        capabilities=VEHICLES[vehicle]['capabilities']
        choices=[kind for kind in capabilities if kind!='fragile' or RULES.wind_vectors[slot%6]==(0,0)]
        kind=rng.choice(choices)
        width=SETTINGS['time_window_width_slots']
        start=max(0,slot-rng.randrange(width))
        end=min(SETTINGS['horizon_slots']-1,start+width-1)
        stop=(index%len(groups))%len(META['delivery_stops'])+1
        parcels.append(Parcel(f'P{index+1:03}',stop,kind,start,end))
    return parcels


class Scheduler:
    def __init__(self,planner,parcels,*,start_slot=0,disabled=None,outages=None,priority_stop=None,busy=None):
        self.planner=planner;self.parcels={p.id:p for p in parcels}
        self.start_slot=start_slot;self.disabled=disabled or {};self.outages=set(outages or [])
        self.priority_stop=priority_stop
        busy=set(busy or [])
        self.domains={pid:[(v['id'],slot) for slot in range(max(start_slot,p.window_start),p.window_end+1)
                         for v in VEHICLES if p.kind in v['capabilities']
                         and slot not in self.outages
                         and (v['id'],slot) not in busy
                         and not (v['id'] in self.disabled and slot>=self.disabled[v['id']])
                         and not (p.kind=='fragile' and RULES.wind and RULES.wind_vectors[slot%6]!=(0,0))]
                      for pid,p in self.parcels.items()}
        self._trip_cache={}

    def trip(self,ids,slot):
        stops=tuple(sorted({self.parcels[pid].stop for pid in ids}))
        key=(stops,slot%6)
        if key not in self._trip_cache:
            self._trip_cache[key]=self.planner.trip([META['delivery_stops'][s-1] for s in stops],slot%6)
        return self._trip_cache[key]

    def violations(self,assignments,travel=True):
        problems=[];groups=defaultdict(list);depot=defaultdict(set)
        for pid,value in assignments.items():
            if pid not in self.parcels or value not in self.domains[pid]:
                problems.append(dict(rule='domain',parcels=[pid],penalty=1));continue
            groups[value].append(pid);depot[value[1]].add(value[0])
        for (vehicle,slot),ids in groups.items():
            units=sum(self.parcels[pid].units for pid in ids)
            if units>SETTINGS['vehicle_capacity']:
                problems.append(dict(rule='capacity',parcels=ids,penalty=units-SETTINGS['vehicle_capacity']))
            if travel and self.trip(ids,slot)>SLOT_BUDGET:
                problems.append(dict(rule='travel_time',parcels=ids,penalty=1))
        for slot,vehicles in depot.items():
            if len(vehicles)>SETTINGS['charging_bays']:
                ids=[pid for (v,s),items in groups.items() if s==slot for pid in items]
                problems.append(dict(rule='depot_bays',parcels=ids,
                                     penalty=len(vehicles)-SETTINGS['charging_bays']))
        return problems

    def legal(self,pid,value,assignments):
        if value not in self.domains[pid]:return False
        candidate=dict(assignments);candidate[pid]=value
        return not self.violations(candidate)

    def backtracking(self,max_assignments=20000,time_limit=12):
        started=perf_counter();tried=0;best={};termination='Infeasible'
        initial={pid:list(values) for pid,values in self.domains.items()}
        def visit(assignments,domains):
            nonlocal tried,best,termination
            if len(assignments)>len(best):best=dict(assignments)
            if len(assignments)==len(self.parcels):return dict(assignments)
            if tried>=max_assignments:termination='Assignment limit';return None
            if perf_counter()-started>time_limit:termination='Time limit';return None
            pid=min(domains,key=lambda p:(len(domains[p]),self.parcels[p].stop!=self.priority_stop,
                                         self.parcels[p].window_end,p))
            for value in sorted(domains[pid],key=lambda v:(v[1],v[0])):
                tried+=1
                if not self.legal(pid,value,assignments):continue
                updated=dict(assignments);updated[pid]=value
                reduced={};valid=True
                for other,values in domains.items():
                    if other==pid:continue
                    feasible=[candidate for candidate in values if self.legal(other,candidate,updated)]
                    if not feasible:valid=False;break
                    reduced[other]=feasible
                if valid:
                    found=visit(updated,reduced)
                    if found is not None:return found
                if termination!='Infeasible':return None
            return None
        solution=visit({},initial) if all(initial.values()) else None
        return self.result(solution if solution is not None else best,
                           'Solved' if solution is not None else termination,tried,started,'MRV + forward checking')

    def min_conflicts(self,seed=6716,iterations=1000,time_limit=12):
        started=perf_counter();rng=Random(seed);tried=0
        if any(not domain for domain in self.domains.values()):
            return self.result({},'Infeasible domain',0,started,'Min-conflicts')
        assignments={pid:rng.choice(domain) for pid,domain in self.domains.items()}
        best=dict(assignments);best_score=float('inf')
        for _ in range(iterations):
            issues=self.violations(assignments)
            score=sum(p['penalty'] for p in issues)
            if score<best_score:best_score=score;best=dict(assignments)
            if not issues:return self.result(assignments,'Solved',tried,started,'Min-conflicts')
            if perf_counter()-started>time_limit:break
            pid=rng.choice(sorted({p for issue in issues for p in issue['parcels']}))
            options=[]
            for value in self.domains[pid]:
                candidate=dict(assignments);candidate[pid]=value;tried+=1
                options.append((sum(p['penalty'] for p in self.violations(candidate)),value))
            minimum=min(score for score,_ in options)
            assignments[pid]=rng.choice([value for score,value in options if score==minimum])
        return self.result(best,'Conflicts remain',tried,started,'Min-conflicts')

    def result(self,assignments,status,tried,started,method):
        problems=self.violations(assignments)
        rows=[dict(**self.parcels[pid].to_dict(),vehicle=value[0],slot=value[1])
              for pid,value in sorted(assignments.items(),key=lambda item:(item[1][1],item[1][0],item[0]))]
        upper=SETTINGS['charging_bays']*SETTINGS['horizon_slots']*SETTINGS['vehicle_capacity']
        return dict(status=status,method=method,assignments=rows,tried=tried,
                    runtime_ms=(perf_counter()-started)*1000,unassigned=len(self.parcels)-len(assignments),
                    conflicts=problems,conflict_score=sum(p['penalty'] for p in problems),
                    depot_capacity_upper_bound=upper,
                    structural_note=(f'{len(self.parcels)} parcels exceed the {upper}-unit upper bound under the documented one-load-per-vehicle-per-slot depot model.'
                                     if len(self.parcels)>upper else None),slot_travel_budget=SLOT_BUDGET)
