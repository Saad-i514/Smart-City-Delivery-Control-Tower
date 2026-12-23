"""Record reproducible simulator experiments. OpenAI calls require --live."""
import argparse
from collections import Counter
import json
from math import sqrt
from statistics import mean,stdev
from scipy.stats import t
from backend.tower.instance import META,PROJECT,STAMP,identified,save_json
from backend.tower.service import ControlTower
from backend.tower.scheduling import Scheduler,make_parcels
from backend.tower.rival import RivalGame,play_game


def interval(values):
    values=list(values);n=len(values)
    average=mean(values) if n else None
    half=float(t.ppf(.975,n-1))*stdev(values)/sqrt(n) if n>1 else None
    return dict(n=n,mean=average,ci95_low=average-half if half is not None else None,
                ci95_high=average+half if half is not None else None)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reuse-days',action='store_true')
    parser.add_argument('--quick',action='store_true',help='Smoke evaluation, not the required full campaign')
    parser.add_argument('--games',type=int,default=30)
    parser.add_argument('--days',type=int,default=10)
    parser.add_argument('--live',action='store_true',help='Run the ten live OpenAI requests')
    parser.add_argument('--report',action='store_true',help='Compile the paper from measured records')
    args=parser.parse_args()
    if args.games<1 or args.days<1:parser.error('Counts must be positive.')
    games,days=(1,1) if args.quick else (args.games,args.days)
    if args.report and (games,days)!=(30,10):parser.error("The paper uses 30 games and ten matched days.")
    print(STAMP,flush=True)
    tower=ControlTower();planner=tower.planner;folder=PROJECT/'results'
    tower.risk.train()
    if not args.reuse_days:
        from days import days as simulate_days
        for c in ('C0','C1','C2'):simulate_days(c,days)
    def record(name,data):
        save_json(folder/(name+'.json'),identified(dict(results=data,smoke=args.quick)))
        print(f'{STAMP} | {name} recorded',flush=True)

    city=planner.city(META['start'],META['delivery_stops'])
    game=RivalGame(city)
    rival=min((p for p in city.component if game.distance(city.initial[0],p)==3),default=city.initial[0])
    search_rows=[]
    for depth in ((2,4) if args.quick else range(1,7)):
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
    for stop in META['delivery_stops']:
        for phase in (0,1,2,3,4,5):
            evidence={'Weather':1,'PublicEvent':1}
            normal=planner.plan(META['start'],[stop],phase)
            risk=planner.plan(META['start'],[stop],phase,True,evidence)
            if set(map(tuple,normal['path']))!=set(map(tuple,risk['path'])):break
        else:continue
        break
    else:raise RuntimeError('No changed route')
    record('risk_routes',dict(normal=normal,risk_aware=risk,phase=phase,evidence=evidence,path_changed=True))
    tuning=[]
    for safety in (2.5,0.5,6.0):
        weights=dict(progress=-1.,safety=safety,delivered=60.,mobility=.5)
        trial=[play_game(planner,seed=i,weights=weights,turns=45) for i in range(6100,6104)]
        score=sum(10*(g['outcome']!='Loss')+g['delivered'] for g in trial)
        tuning.append(dict(weights=weights,score=score,runs=[{k:v for k,v in g.items() if k!='history'} for g in trial]))
    best=max(tuning,key=lambda x:x['score'])['weights']
    record('tuning',dict(candidates=tuning,selected=best))
    outcomes=[]
    for index in range(games):
        result=play_game(planner,seed=6716+index,weights=best,depth=2 if args.quick else None,
                         turns=12 if args.quick else 130)
        result.pop('history',None);outcomes.append(result)
        print(f'{STAMP} | Game {index+1}/{games}: {result["outcome"]}',flush=True)
    def wilson(k):
        z=1.959964;p=k/games;d=1+z*z/games
        mid=(p+z*z/(2*games))/d
        h=z*sqrt(p*(1-p)/games+z*z/(4*games**2))/d
        return [max(0,mid-h),min(1,mid+h)]
    record('rival_games',dict(proportions={k:wilson(sum(g['outcome']==k for g in outcomes)) for k in ('Win','Draw','Loss')},replans=interval(g['replans'] for g in outcomes),runs=outcomes,outcomes=dict(Counter(row['outcome'] for row in outcomes)),
                              mean_cost=interval(row['cost'] for row in outcomes)))

    summarize(games,days,args.quick)
    if args.live:
        from evaluate_dispatch import main as evaluate
        evaluate()
    if args.report:
        import build_report

def summarize(games=30,days=10,quick=False):
    folder=PROJECT/'results'
    full=not quick and games>=30 and days>=10
    rows=[]
    for name in ['rival_search','csp_comparison','risk_queries','risk_routes','tuning','rival_games']:
        data=json.loads((folder/(name+'.json')).read_text())
        assert data['smoke']==quick
        rows.append(dict(experiment=name,results=data['results']))
    assert len(rows[-1]['results']['runs'])==games
    runs=[];summaries=[]
    for configuration in ('C0','C1','C2'):
        group=[]
        for index in range(days):
            result=json.loads((folder/'days'/f'{configuration}_{index}.json').read_text())
            result.pop('frames',None);result.pop('parcel_status',None)
            group.append(result);runs.append(result)
            print(f'{STAMP} | {configuration} day {index+1}/{days}: {result["delivered"]}/{result["total"]} delivered',flush=True)
        summaries.append(dict(configuration=configuration,
            **{metric:interval(row[metric] for row in group) for metric in
               ('on_time_rate','total_cost','interceptions','replans','slips')}))
    integrated=dict(runs=runs,summary=summaries)
    save_json(folder/'integrated_days.json',identified(dict(results=integrated,smoke=quick)))
    rows.append(dict(experiment='integrated_days',results=integrated))
    save_json(folder/'experiment_summary.json',identified(dict(
        status='Full simulator campaign' if full
        else 'Smoke or partial evaluation — not the final semester campaign',
        games=games,days_per_configuration=days,full_counts=full,smoke=quick,
        results=rows,
        dispatcher_file='dispatcher.json')))
    print(STAMP,'Saved results/experiment_summary.json',flush=True)


if __name__=='__main__':main()
