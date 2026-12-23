"""Live evaluation. Only synthetic prompts, fleet/stop context and risk facts go to the model."""
from launch import environment
from backend.tower.instance import PROJECT,STAMP,identified,save_json
from backend.tower.dispatcher import Dispatcher
from backend.tower.service import ControlTower

class Evaluation(Dispatcher):
    @staticmethod
    def compact(result):
        if 'probability' in result:return Dispatcher.compact(result)
        return {'executed':True}

cases=[
('What is the probability of delay in rain at rush hour?', 'query_risk',dict(target='Delay',evidence=dict(weather='rain',rush_hour=True))),
('Is a public event likely given congestion?', 'query_risk',dict(target='PublicEvent',evidence=dict(congestion=True))),
('Estimate delay with driver fatigue using 1000 rejection samples.', 'query_risk',dict(target='Delay',samples=1000,evidence=dict(driver_fatigue=True))),
('Plan V1 only to stop 2 starting at phase 0.', 'plan_route',dict(vehicle_id='V1',stop_ids=[2],phase=0)),
('Route V3 through stops 1 and 3 only, stop 3 first.', 'plan_route',dict(vehicle_id='V3',stop_ids=[1,3],priority_stop=3)),
('Give V4 a risk aware route only to stop 4 in rain.', 'plan_route',dict(vehicle_id='V4',stop_ids=[4],risk_aware=True,evidence=dict(weather='rain'))),
('Reschedule from slot 3 with V2 broken down.', 'reschedule',dict(start_slot=3,broken_vehicle='V2')),
('Reschedule from slot zero prioritizing stop 1.', 'reschedule',dict(start_slot=0,priority_stop=1)),
('Simulate one C0 day with seed 6716 and no disruptions.', 'simulate',dict(configuration='C0',seed=6716,disruptions=False)),
('Plan a route for V99 to stop 9.', None,{})]

def matches(actual,expected):
    if isinstance(expected,dict):return isinstance(actual,dict) and all(matches(actual.get(k),v) for k,v in expected.items())
    return actual==expected

def main():
    environment()
    agent=Evaluation(ControlTower())
    rows=[]
    print(STAMP,flush=True)
    for prompt,tool,expected in cases:
        try:r=agent.ask(prompt)
        except RuntimeError as exc:r=dict(status=str(exc),calls=[])
        calls=r['calls']
        ok=(len(calls)==1 and calls[0]['validated'] and calls[0]['tool']==tool and matches(calls[0]['arguments'],expected)) if tool else not calls
        rows.append(dict(prompt=prompt,expected_tool=tool,expected_args=expected,calls=calls,status=r['status'],answer=r.get('answer',''),passed=ok and r['status']=='Completed'))
        print(STAMP,len(rows),r['status'],rows[-1]['passed'],flush=True)
        save_json(PROJECT/'results'/'dispatcher.json',identified(dict(model=agent.model,requests=rows)))
        if r['status'] in ('AuthenticationError','PermissionDeniedError','RateLimitError','APIConnectionError'):break
if __name__=='__main__':main()
