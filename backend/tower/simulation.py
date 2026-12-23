"""Rolling slot simulation driven by OEL routes, CSP, delay risk and the rival."""
from dataclasses import dataclass,field
from random import Random
from time import perf_counter
from .instance import META,SETTINGS,VEHICLES,TERRAINS,RULES
from .scheduling import Parcel,Scheduler,SLOT_BUDGET,make_parcels
from .rival import RivalGame

TICKS_PER_SLOT=121

@dataclass
class Agent:
    id:str
    position:tuple
    cargo:list=field(default_factory=list)
    instructions:list=field(default_factory=list)
    city:object=None
    state:tuple|None=None
    returning:bool=False
    spent:float=0.0
    delivered:int=0
    status:str='At depot'
    last_load:int=-1


class DaySimulator:
    def __init__(self,planner,risk):
        self.planner=planner;self.risk=risk

    def run(self,seed=6716,configuration='C2',disruptions=True):
        if configuration not in ('C0','C1','C2'):raise ValueError('Choose C0, C1 or C2.')
        arrivals=Random(seed+100000);rng=Random(seed);risk_aware=configuration=='C2'
        parcels=make_parcels(seed=seed)
        status={p.id:'Pending' for p in parcels}
        agents=[Agent(v['id'],tuple(META['start'])) for v in VEHICLES]
        grid_city=self.planner.city(META['start'],META['delivery_stops'])
        depot=tuple(META['start']);start_cell=grid_city.cell(depot)
        rival=min((p for p in grid_city.component if 5<=abs(grid_city.point(p)[0]-depot[0])+abs(grid_city.point(p)[1]-depot[1])<=7),default=start_cell)
        world_weather=int(rng.random()<.28);public=int(rng.random()<.16)
        fatigue={a.id:int(rng.random()<.23) for a in agents}
        total_cost=0.0;interceptions=slips=replans=reschedules=on_time=0
        events=[];frames=[];disabled={};outages=set();schedule_status='Not scheduled'
        assigned={};started=perf_counter()

        def evidence(agent):
            return dict(Weather=world_weather,DriverFatigue=fatigue[agent.id],PublicEvent=public)
        def plan_agent(agent,phase):
            nonlocal replans
            goals=[META['delivery_stops'][p.stop-1] for p in agent.cargo]
            if not goals:goals=[depot]
            route=self.planner.plan(agent.position,goals,phase,risk_aware,evidence(agent),end_at_goal=agent.returning)
            replans+=1
            if route['status']!='Solved':
                agent.instructions=[];agent.status=route['status'];return False
            agent.city=self.planner.model(goals,phase,risk_aware,evidence(agent),agent.returning)
            cell=agent.city.cell(agent.position)
            agent.state=(cell,agent.city.stop_bits.get(cell,0),phase,0);agent.instructions=list(route.get('instructions',[]))
            agent.status='Returning' if agent.returning else 'Delivering'
            return True
        def capture(agent,slot):
            nonlocal interceptions
            interceptions+=1;disabled[agent.id]=slot
            for parcel in agent.cargo:status[parcel.id]='Intercepted'
            agent.cargo=[];agent.instructions=[];agent.returning=False;agent.status='Intercepted'
            events.append(dict(slot=slot,type='interception',message=f'{agent.id} was intercepted; its undelivered cargo is counted as failed.'))
        def frame(slot,tick,event=''):
            frames.append(dict(slot=slot,tick=tick,
                vehicles=[dict(id=a.id,position=list(a.position),delivered=a.delivered,status=a.status) for a in agents],
                rival=list(grid_city.point(rival)),delivered=sum(v=='Delivered' for v in status.values()),
                cost=total_cost,event=event))
        frame(0,0,'Day initialized')
        for slot in range(SETTINGS['horizon_slots']):
            for agent in agents:agent.spent=0.0
            if disruptions:
                for event in SETTINGS['disruptions']:
                    if event['slot']!=slot:continue
                    kind=event['type'];target=event['target']
                    if kind=='rush_parcel':
                        first=len(parcels)+1
                        added=[Parcel(f'P{first+i:03}',arrivals.randrange(1,5),'standard',slot,
                                      min(7,slot+SETTINGS['time_window_width_slots']-1)) for i in range(target)]
                        parcels.extend(added);status.update({p.id:'Pending' for p in added})
                        message=f'{target} urgent parcels entered the queue.'
                    elif kind=='vehicle_breakdown':
                        agent=agents[target];disabled[agent.id]=slot;agent.status='Broken down'
                        for parcel in agent.cargo:status[parcel.id]='Stranded'
                        agent.cargo=[];agent.instructions=[];agent.returning=False
                        message=f'{agent.id} broke down and is excluded from new assignments.'
                    elif kind=='depot_outage':
                        outages.update(range(slot,min(8,slot+target)))
                        message=f'Depot loading is unavailable for {target} slot(s).'
                    else:
                        raise ValueError('This generated disruption type needs a model implementation.')
                    events.append(dict(slot=slot,type=kind,message=message))
            for p in parcels:
                if status[p.id]=='Pending' and p.window_end<slot:status[p.id]='Expired'
            pending=[p for p in parcels if status[p.id]=='Pending' and p.window_end>=slot]
            busy={(a.id,slot) for a in agents if a.position!=depot or a.cargo or a.returning}
            if configuration!='C0' and pending:
                scheduler=Scheduler(self.planner,pending,start_slot=slot,disabled=disabled,outages=outages,busy=busy)
                solved=scheduler.backtracking(time_limit=60)
                assigned={row['id']:(row['vehicle'],row['slot']) for row in solved['assignments']}
                schedule_status=solved['status'];reschedules+=1
                events.append(dict(slot=slot,type='reschedule',message=f'MRV/forward checking: {schedule_status}; {len(assigned)} pending parcels assigned.'))
            elif configuration=='C0':
                # Planner-only baseline: a capability-compatible round robin,
                # intentionally without a time-window/bay/capacity CSP.
                assigned={}
                for index,p in enumerate(pending):
                    capable=[v['id'] for v in VEHICLES if p.kind in v['capabilities'] and v['id'] not in disabled]
                    if capable and p.window_start<=slot:assigned[p.id]=(capable[index%len(capable)],slot)
                schedule_status='Planner-only baseline'
            used_bays=set()
            for agent in agents:
                if agent.cargo or agent.returning:
                    agent.instructions=[]
            for tick in range(TICKS_PER_SLOT):
                phase=(slot*TICKS_PER_SLOT+tick)%6
                for agent in agents:
                    if agent.id in disabled or agent.spent>=SLOT_BUDGET:continue
                    if agent.position==depot and not agent.cargo and not agent.returning:
                        if agent.last_load==slot or slot in outages:continue
                        if agent.id not in used_bays and len(used_bays)>=SETTINGS['charging_bays']:continue
                        ready=[p for p in parcels if status[p.id]=='Pending' and assigned.get(p.id)==(agent.id,slot)]
                        ready=[p for p in ready if not(p.kind=='fragile' and RULES.wind_vectors[phase]!=(0,0))]
                        if not ready:continue
                        agent.cargo=ready[:SETTINGS['vehicle_capacity']]
                        for p in agent.cargo:status[p.id]='In transit'
                        used_bays.add(agent.id);agent.last_load=slot;agent.instructions=[]
                    if not agent.cargo and not agent.returning:continue
                    if not agent.instructions:
                        if not plan_agent(agent,phase):continue
                        if not agent.instructions:
                            agent.returning=False;agent.status='At depot';continue
                    city=agent.city
                    state=(city.cell(agent.position),agent.state[1],phase,0)
                    wanted=agent.instructions[0]
                    choices=list(city.successors(state))
                    edge=next((e for e in choices if e[2][0].action==wanted and not e[2][1]),None)
                    if edge is None:
                        agent.instructions=[];continue
                    local_rival=city.cell(grid_city.point(rival))
                    gap=abs(agent.position[0]-grid_city.point(rival)[0])+abs(agent.position[1]-grid_city.point(rival)[1])
                    if gap<=4:
                        decision=RivalGame(city).choose(state,local_rival,prune=True)
                        if decision['choice'] is not None:
                            target,_,action,charge=decision['choice'];edge=(target,charge,action)
                            if action[0].action!=wanted:agent.instructions=[]
                    slipped=rng.random()<META['slip_probability']
                    if slipped:
                        alternatives=[e for e in choices if e[0]!=edge[0] and not e[2][1]]
                        if alternatives:edge=rng.choice(alternatives);slips+=1;agent.instructions=[]
                    target,objective,(move,used)=edge
                    # Report the same physical-cost definition in C0/C1/C2;
                    # risk inflation is a planning objective, not fabricated fuel.
                    base=sum(META['terrain_cost'][TERRAINS[int(city.grid[city.point(c)])]] for c in move.cells)
                    if move.action=='WAIT':base=min(META['terrain_cost'].values())
                    multiplier=RULES.rush_multiplier if RULES.rush and phase in RULES.rush_phases and move.action!='WAIT' else 1
                    physical=base*multiplier
                    pdelay=float(self.risk.spatial(phase,evidence(agent))[city.point(target[0])])
                    delay=physical*rng.uniform(.4,1.1) if rng.random()<pdelay else 0.0
                    spent=physical+delay
                    agent.spent+=spent;total_cost+=spent
                    agent.position=city.point(target[0]);agent.state=target
                    if agent.instructions:agent.instructions.pop(0)
                    visited={city.point(c) for c in move.cells}
                    if local_rival in move.cells:
                        capture(agent,slot);continue
                    delivered=[p for p in agent.cargo if tuple(META['delivery_stops'][p.stop-1]) in visited]
                    for parcel in delivered:
                        status[parcel.id]='Delivered';agent.delivered+=1
                        arrival=slot+agent.spent/SLOT_BUDGET
                        if parcel.window_start<=arrival<=parcel.window_end+1:on_time+=1
                    if delivered:
                        agent.cargo=[p for p in agent.cargo if p not in delivered]
                    if not agent.cargo and not agent.returning:
                        agent.returning=True;agent.instructions=[]
                    if agent.returning and agent.position==depot:
                        agent.returning=False;agent.instructions=[];agent.status='At depot'
                active=[a for a in agents if a.id not in disabled and (a.cargo or a.returning)]
                if active:
                    courier=min(active,key=lambda a:abs(a.position[0]-grid_city.point(rival)[0])+abs(a.position[1]-grid_city.point(rival)[1]))
                    target=grid_city.cell(courier.position)
                    rival=min((rival,*grid_city._adj[rival]),key=lambda c:(abs(grid_city.point(c)[0]-courier.position[0])+abs(grid_city.point(c)[1]-courier.position[1]),c))
                    for agent in active:
                        if grid_city.cell(agent.position)==rival:capture(agent,slot)
                if tick%3==0:frame(slot,tick)
            frame(slot,TICKS_PER_SLOT-1,f'Slot {slot+1} completed')
        delivered=sum(v=='Delivered' for v in status.values())
        return dict(seed=seed,configuration=configuration,delivered=delivered,total=len(parcels),
                    on_time=on_time,on_time_rate=on_time/len(parcels),total_cost=total_cost,
                    interceptions=interceptions,slips=slips,replans=replans,reschedules=reschedules,
                    weather=world_weather,public_event=public,fatigue=fatigue,urgent_stops=[p.stop for p in parcels[41:]],events=events,frames=frames,schedule_status=schedule_status,
                    parcel_status=status,runtime_ms=(perf_counter()-started)*1000,
                    assumptions='121 motion rounds and 360 travel-cost units per slot; loaded vehicles return to depot before the next load; explicit one-load-per-slot depot model.')
