"""Record reproducible simulator experiments. Never makes an OpenAI request."""
import argparse
from collections import Counter
import json
from math import sqrt
from pathlib import Path
from statistics import mean,stdev
from time import perf_counter
from scipy.stats import t
from backend.tower.instance import META,PROJECT,STAMP,identified,save_json
from backend.tower.service import ControlTower
from backend.tower.scheduling import Scheduler,make_parcels
from backend.tower.rival import RivalGame,play_game
from backend.tower.simulation import DaySimulator


def interval(values):
    values=list(values);n=len(values)
    average=mean(values) if n else None
    half=float(t.ppf(.975,n-1))*stdev(values)/sqrt(n) if n>1 else None
    return dict(n=n,mean=average,ci95_low=average-half if half is not None else None,
                ci95_high=average+half if half is not None else None)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quick',action='store_true',help='Smoke evaluation, not the required full campaign')
    parser.add_argument('--games',type=int,default=30)
    parser.add_argument('--days',type=int,default=10)
    args=parser.parse_args()
    if args.games<1 or args.days<1:parser.error('Counts must be positive.')
    games,days=(1,1) if args.quick else (args.games,args.days)
    full=not args.quick and games>=30 and days>=10
    print(STAMP,flush=True)
    tower=ControlTower();planner=tower.planner;folder=PROJECT/'results'
    rows=[];started=perf_counter()
    def record(name,data):
        save_json(folder/(name+'.json'),identified(dict(results=data,smoke=args.quick)))
        rows.append(dict(experiment=name,results=data))
        print(f'{name}: recorded',flush=True)

    city=planner.city(META['start'],META['delivery_stops'])
    game=RivalGame(city)
    rival=min((p for p in city.component if game.distance(city.initial[0],p)==3),default=city.initial[0])
    search_rows=[]
    for depth in ((2,4) if args.quick else (2,4,6)):
        for prune in (False,True):
            result=game.choose(city.initial,rival,depth,prune)
            search_rows.append({key:value for key,value in result.items() if key!='choice'})
    record('rival_search',search_rows)

    csp=[]
    for count in (41,125):
        for method in ('backtracking','min_conflicts'):
            solver=Scheduler(planner,make_parcels(count))
            result=(solver.backtracking(time_limit=2 if args.quick else 35)
                    if method=='backtracking' else solver.min_conflicts(time_limit=2 if args.quick else 35))
            csp.append(dict(parcels=count,**result))
    record('csp_comparison',csp)

    queries=[]
    for target,evidence in [('Delay',{'Weather':1,'RushHour':1}),
                            ('PublicEvent',{'Congestion':1}),
                            ('PublicEvent',{'Congestion':1,'Weather':1})]:
        exact=tower.risk.exact(target,evidence)
        samples=[]
        for size in ((1000,) if args.quick else (1000,100000)):
            result=tower.risk.rejection(target,evidence,size)
            result['absolute_error']=abs(result['probability']-exact) if result['probability'] is not None else None
            samples.append(result)
        queries.append(dict(target=target,evidence=evidence,exact=exact,sampling=samples))
    record('risk_queries',queries)
    normal=planner.plan(META['start'],[META['delivery_stops'][0]],risk=False)
    risk=planner.plan(META['start'],[META['delivery_stops'][0]],risk=True,evidence={'Weather':1,'RushHour':1})
    record('risk_routes',dict(normal=normal,risk_aware=risk,path_changed=normal['path']!=risk['path'],
                              note='Different objectives: do not compare these costs as realized travel cost.'))

    outcomes=[]
    for index in range(games):
        result=play_game(planner,seed=6716+index,depth=2 if args.quick else None,
                         turns=12 if args.quick else 130)
        result.pop('history',None);outcomes.append(result)
        print(f'Game {index+1}/{games}: {result["outcome"]}',flush=True)
    record('rival_games',dict(runs=outcomes,outcomes=dict(Counter(row['outcome'] for row in outcomes)),
                              mean_cost=interval(row['cost'] for row in outcomes)))

    runs=[];summaries=[]
    for configuration in ('C0','C1','C2'):
        group=[]
        for index in range(days):
            result=DaySimulator(planner,tower.risk).run(6716+index,configuration,True)
            result.pop('frames',None);result.pop('parcel_status',None)
            group.append(result);runs.append(result)
            print(f'{configuration} day {index+1}/{days}: {result["delivered"]}/{result["total"]} delivered',flush=True)
        summaries.append(dict(configuration=configuration,
            **{metric:interval(row[metric] for row in group) for metric in
               ('on_time_rate','total_cost','interceptions','replans','slips')}))
    record('integrated_days',dict(runs=runs,summary=summaries))
    save_json(folder/'experiment_summary.json',identified(dict(
        status='Full count campaign recorded; tuning, live dispatcher evaluation and IEEE report pending' if full
        else 'Smoke or partial evaluation — not the final semester campaign',
        games=games,days_per_configuration=days,full_counts=full,smoke=args.quick,
        elapsed_seconds=perf_counter()-started,results=rows,
        pending=['Evaluation-weight tuning','Ten successful live dispatcher requests',
                 '8–10 page IEEE report and ethics discussion','Demo recording'])))
    print('Saved results/experiment_summary.json',flush=True)


if __name__=='__main__':main()
