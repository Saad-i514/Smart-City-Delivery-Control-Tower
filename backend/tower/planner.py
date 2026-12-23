"""Public plan(start, goals) and cost(a,b), backed by the unchanged OEL search."""
from dataclasses import replace
from threading import RLock
import numpy as np
from .instance import City, GRID, META, RULES, SETTINGS, TERRAINS, replay, search


class WeightedCity(City):
    def __init__(self,*args,entry_multipliers=None,required_end=None,**kwargs):
        self.entry_multipliers=entry_multipliers
        self.required_end=required_end
        super().__init__(*args,**kwargs)

    def successors(self,state):
        for target,cost,action in super().successors(state):
            if self.required_end is not None:
                target=(target[0],int(target[0]==self.cell(self.required_end)),target[2],target[3])
            yield target,cost,action

    def vector_cost_map(self):
        costs=super().vector_cost_map()
        if self.entry_multipliers is not None:
            if self.entry_multipliers.shape != self.grid.shape or not np.isfinite(self.entry_multipliers).all() or np.any(self.entry_multipliers<1):
                raise ValueError('Risk weights must be finite, >=1, and match the grid.')
            costs=costs*self.entry_multipliers
        return costs


class Planner:
    def __init__(self):
        self.grid=GRID.copy()
        self.costs=tuple(META['terrain_cost'][t] for t in TERRAINS)
        self.cache={}
        self.models={}
        self.lock=RLock()
        self.risk_model=None
        self.calls=0

    def valid(self,point):
        return (len(point)==2 and all(type(v) is int for v in point) and
                0<=point[0]<self.grid.shape[0] and 0<=point[1]<self.grid.shape[1] and self.grid[tuple(point)]>=0)

    def city(self,start,goals,phase=0,risk=False,evidence=None,end_at_goal=False):
        goals=tuple(dict.fromkeys(tuple(point) for point in goals))
        multiplier=None
        if risk:
            if self.risk_model is None:
                raise RuntimeError('The risk model has not been trained.')
            probabilities=self.risk_model.spatial(phase,evidence or {})
            multiplier=1+SETTINGS['risk_lambda']*probabilities
        return WeightedCity(self.grid,self.costs,tuple(start),tuple(tuple(p) for p in goals),
                            replace(RULES,start_phase=phase),META['instance_id'],entry_multipliers=multiplier,
                            required_end=tuple(goals[0]) if end_at_goal else None)

    def model(self,goals,phase,risk,evidence,end_at_goal):
        goals=tuple(set(map(tuple,goals)))
        if not risk:evidence=None
        with self.lock:
            model_key=(tuple(sorted(goals)),risk,phase if risk else None,
                       tuple(sorted((evidence or {}).items())),end_at_goal)
            if model_key not in self.models:
                if len(self.models)>=24:self.models.pop(next(iter(self.models)))
                self.models[model_key]=self.city(META['start'],tuple(sorted(goals)),phase,risk,evidence,end_at_goal)
            return self.models[model_key]

    def plan(self,start,goals,phase=0,risk=False,evidence=None,priority=None,end_at_goal=False):
        start=tuple(start)
        goals=tuple(dict.fromkeys(tuple(p) for p in goals))
        if not self.valid(start) or any(not self.valid(p) for p in goals):
            raise ValueError('Route coordinates must be free cells in the official city.')
        if not 0<=phase<RULES.period or len(goals)>8:
            raise ValueError('Invalid phase or too many distinct goals.')
        if end_at_goal and len(goals)!=1:
            raise ValueError('Docking routes require one final cell.')
        if priority is not None:
            priority=tuple(priority)
            if priority not in goals:
                raise ValueError('Priority stop must be included in the route goals.')
            first=self.plan(start,[priority],phase,risk,evidence)
            if first['status']!='Solved':
                return first
            other=[p for p in goals if p!=priority]
            actual=tuple(first['path'][-1])
            second=self.plan(actual,other,first['end_phase'],risk,evidence)
            if second['status']!='Solved':
                return second
            # Wind can carry the courier beyond the priority stop. Continue from
            # the actual final cell, rather than teleporting back to the stop.
            return dict(status='Solved',path=first['path']+second['path'][1:],
                        cost=first['cost']+second['cost'],expanded=first['expanded']+second['expanded'],
                        steps=first['steps']+second['steps'],end_phase=second['end_phase'],
                        stops=[list(p) for p in goals],risk_aware=risk,priority=list(priority),
                        instructions=first['instructions']+second['instructions'])
        if not goals or all(p==start for p in goals):
            return dict(status='Solved',path=[list(start)],cost=0.0,expanded=0,steps=0,
                        end_phase=phase,stops=[list(p) for p in goals],risk_aware=risk,instructions=[])
        key=(start,tuple(sorted(goals)),phase,risk,tuple(sorted((evidence or {}).items())),end_at_goal)
        with self.lock:
            self.calls+=1
            if key in self.cache:
                return self.cache[key]
            city=self.model(goals,phase,risk,evidence,end_at_goal)
            cell=city.cell(start)
            initial=(cell,city.stop_bits.get(cell,0),phase,0)
            result=search(city,'A*','RTT',max_expansions=150000,time_limit=20,memory_mb=128,initial=initial)
            records=replay(city,result)
            path=[list(start)]
            for record in records[1:]:
                path.extend([list(city.point(c)) for c in record['cells']])
            output=dict(status=result['status'],path=path if records else [],cost=result['cost'],
                        expanded=result['expanded'],steps=result['steps'],
                        end_phase=records[-1]['state'][2] if records else phase,
                        stops=[list(p) for p in goals],risk_aware=risk,
                        instructions=[move.action for move,used in result['actions']])
            self.cache[key]=output
            return output

    def cost(self,a,b,phase=0,risk=False,evidence=None):
        result=self.plan(a,[b],phase,risk,evidence,end_at_goal=True)
        if result['status']!='Solved':
            raise ValueError('No complete route under the planner budget.')
        return result['cost']

    def trip(self,goals,phase=0):
        """One depot load visits a delivery subset and returns to the depot."""
        if not goals:
            return 0.0
        result=self.plan(META['start'],goals,phase)
        if result['status']!='Solved':
            return float('inf')
        return result['cost']+self.cost(result['path'][-1],META['start'],result['end_phase'])
