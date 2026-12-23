"""Application state shared by HTTP endpoints and validated dispatcher tools."""
from threading import RLock
from pathlib import Path
import os
from .instance import DATA,GRID,META,SETTINGS,VEHICLES,PROJECT,STAMP,identified
from .planner import Planner
from .risk import RiskModel
from .scheduling import Scheduler,make_parcels
from .simulation import DaySimulator


class ControlTower:
    def __init__(self):
        self.lock=RLock();self.planner=Planner()
        self.risk=RiskModel(self.planner)
        if (PROJECT/'results'/'risk_model.json').exists():self.risk.load()
        elif os.environ.get('VERCEL'):
            raise RuntimeError('The deployment must include results/risk_model.json. Train it locally before deploying.')
        else:self.risk.train()
        self.planner.risk_model=self.risk
        self.parcels=make_parcels();self.current_schedule=None
        self.latest_routes={};self.last_run=None
        self.rival=next(p for p in sorted(self.planner.city(META['start'],META['delivery_stops']).component)
                        if abs(divmod(p,GRID.shape[1])[0]-META['start'][0])+abs(divmod(p,GRID.shape[1])[1]-META['start'][1])==6)

    def schedule(self,method='backtracking',size='daily',seed=6716,start_slot=0,broken_vehicle=None,priority_stop=None):
        if broken_vehicle is not None and broken_vehicle not in {v['id'] for v in VEHICLES}:
            raise ValueError('Unknown vehicle ID.')
        if priority_stop is not None and not 1<=priority_stop<=len(META['delivery_stops']):
            raise ValueError('Unknown delivery stop.')
        parcels=make_parcels(SETTINGS['parcels_per_day'] if size=='daily' else SETTINGS['stress_test_parcels'],seed)
        scheduler=Scheduler(self.planner,parcels,start_slot=start_slot,
                            disabled={broken_vehicle:start_slot} if broken_vehicle else {},priority_stop=priority_stop)
        result=scheduler.backtracking(time_limit=35) if method=='backtracking' else scheduler.min_conflicts(seed=seed)
        if size=='daily':
            self.parcels=parcels;self.current_schedule=result
            self.latest_routes={}
        return identified(result)

    def route(self,vehicle_id='V1',stop_ids=None,risk_aware=True,phase=0,priority_stop=None,evidence=None):
        if vehicle_id not in {v['id'] for v in VEHICLES}:raise ValueError('Unknown vehicle ID.')
        stop_ids=stop_ids or list(range(1,len(META['delivery_stops'])+1))
        if any(type(i) is not int or not 1<=i<=len(META['delivery_stops']) for i in stop_ids):
            raise ValueError('Stop IDs must belong to this assigned instance.')
        if priority_stop is not None and priority_stop not in stop_ids:raise ValueError('Priority stop must be selected.')
        goals=[META['delivery_stops'][i-1] for i in stop_ids]
        result=self.planner.plan(META['start'],goals,phase,risk_aware,evidence,
                                 priority=META['delivery_stops'][priority_stop-1] if priority_stop else None)
        color=next(v['color'] for v in VEHICLES if v['id']==vehicle_id)
        output=identified(dict(result,vehicle=vehicle_id,color=color))
        self.latest_routes[vehicle_id]=output
        return output

    def query_risk(self,target,evidence,samples=0):
        probability=self.risk.exact(target,evidence)
        sampled=self.risk.rejection(target,evidence,samples) if samples else None
        return identified(dict(target=target,evidence=evidence,probability=probability,sampling=sampled,
                               trained_trials=self.risk.sample_count,source='Learned simulator-count CPTs; pgmpy exact inference'))

    def simulate(self,seed=6716,configuration='C2',disruptions=True):
        self.last_run=identified(DaySimulator(self.planner,self.risk).run(seed,configuration,disruptions))
        return self.last_run

    def bootstrap(self,dispatcher):
        if self.current_schedule is None:self.schedule()
        if not self.latest_routes:
            for vehicle in VEHICLES:
                assignments=[row for row in self.current_schedule['assignments'] if row['vehicle']==vehicle['id']]
                if assignments:
                    earliest=min(row['slot'] for row in assignments)
                    stops=sorted({row['stop'] for row in assignments if row['slot']==earliest})
                else:continue
                self.route(vehicle['id'],stops,True,evidence={'Weather':0})
        return identified(dict(members=DATA['members'],
            instance=dict(id=META['instance_id'],size=META['grid_size'],grid=GRID.tolist(),
                          start=META['start'],stops=META['delivery_stops'],terrain_cost=META['terrain_cost'],
                          rival=list(divmod(self.rival,GRID.shape[1]))),
            project=SETTINGS,vehicles=VEHICLES,parcels=[p.to_dict() for p in self.parcels],
            schedule=self.current_schedule,routes=list(self.latest_routes.values()),
            risk_grid=self.risk.spatial(0,{'Weather':0}).tolist(),risk=self.risk.describe(),
            delay_probability=self.risk.exact('Delay',{'Weather':0,'RushHour':0}),
            dispatcher=dispatcher.status()))
