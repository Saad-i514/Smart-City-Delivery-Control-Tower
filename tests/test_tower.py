"""Functional checks using the real official city, algorithms and HTTP app."""
import hashlib
from itertools import product
import json
import pytest
from fastapi.testclient import TestClient
from backend.tower.api import app,runtime
from backend.tower.instance import GRID,META,PROJECT,SETTINGS,STAMP,VEHICLES
from backend.tower.scheduling import Scheduler,make_parcels
from backend.tower.rival import RivalGame
from backend.tower.dispatcher import Dispatcher,MODELS


@pytest.fixture(scope='module')
def tower():
    return runtime().tower


def test_official_data_and_preserved_core():
    assert META['instance_id']=='6716c2c3' and GRID.shape==(38,38)
    assert SETTINGS['fleet_size']==4 and SETTINGS['vehicle_capacity']==7
    assert SETTINGS['stress_test_parcels']==125 and SETTINGS['risk_lambda']==1.59
    assert all(value in STAMP for value in ('508313','534701','534659'))
    provenance=json.loads((PROJECT/'docs/oel_provenance.json').read_text())
    for name,record in provenance.items():
        assert hashlib.sha256((PROJECT/'oel_core'/name).read_bytes()).hexdigest()==record['original_sha256']


def test_route_replays_real_wind_costs_and_duplicate_goals(tower):
    goals=[META['delivery_stops'][0]]*2
    result=tower.planner.plan(META['start'],goals,phase=0)
    assert result['status']=='Solved'
    city=tower.planner.city(META['start'],goals,phase=0)
    state=city.initial;cost=0;path=[list(city.start)]
    for direction in result['instructions']:
        state,charge,action=next(edge for edge in city.successors(state) if edge[2][0].action==direction)
        cost+=charge;path.extend([list(city.point(c)) for c in action[0].cells])
    assert state[1]==city.goal and cost==pytest.approx(result['cost'])
    assert path==result['path'] and state[2]==result['end_phase']


def test_docking_route_really_ends_at_requested_cell(tower):
    stop=META['delivery_stops'][0]
    result=tower.planner.plan(META['start'],[stop],phase=0,end_at_goal=True)
    assert result['status']=='Solved' and result['path'][-1]==stop
    assert tower.planner.cost(META['start'],stop)==result['cost']


def test_exact_inference_matches_independent_joint_enumeration(tower):
    risk=tower.risk;evidence={'Weather':1,'RushHour':1};numerator=denominator=0.0
    nodes=list(risk.probabilities)
    for states in product((0,1),repeat=len(nodes)):
        row=dict(zip(nodes,states));probability=1.0
        for node in nodes:probability*=risk.probabilities[node][row[node]][risk.column(node,row)]
        if all(row[key]==value for key,value in evidence.items()):
            denominator+=probability
            if row['Delay']:numerator+=probability
    assert risk.exact('Delay',evidence)==pytest.approx(numerator/denominator)
    assert risk.exact('PublicEvent',{'Congestion':1,'Weather':1})<risk.exact('PublicEvent',{'Congestion':1})
    with pytest.raises(ValueError):risk.exact('Delay',{'Weather':.5})


def test_handwritten_rejection_sampler(tower):
    evidence={'Weather':1,'RushHour':1}
    result=tower.risk.rejection('Delay',evidence,100000)
    assert result['drawn']==100000 and 0<result['accepted']<100000
    assert abs(result['probability']-tower.risk.exact('Delay',evidence))<.025


def test_daily_csp_is_complete_and_independently_legal(tower):
    result=tower.schedule()
    assert result['status']=='Solved' and len(result['assignments'])==41
    vehicles={v['id']:v for v in VEHICLES};loads={};departures={}
    for row in result['assignments']:
        assert row['kind'] in vehicles[row['vehicle']]['capabilities']
        assert row['window_start']<=row['slot']<=row['window_end']
        key=(row['vehicle'],row['slot']);loads[key]=loads.get(key,0)+row['units']
        departures.setdefault(row['slot'],set()).add(row['vehicle'])
        if row['kind']=='fragile':assert row['slot']%6 in (1,3,5)
    assert max(loads.values())<=7 and max(map(len,departures.values()))<=2
    assert not result['conflicts'] and result['unassigned']==0


def test_csp_detects_capacity_bays_and_disabled_vehicle(tower):
    solver=Scheduler(tower.planner,make_parcels(125))
    ids=[pid for pid,domain in solver.domains.items() if ('V1',0) in domain][:8]
    assert len(ids)==8
    assert any(p['rule']=='capacity' for p in solver.violations({pid:('V1',0) for pid in ids},travel=False))
    disabled=Scheduler(tower.planner,make_parcels(),disabled={'V2':3},outages={6})
    assert all(slot!=6 and not (v=='V2' and slot>=3) for domain in disabled.domains.values() for v,slot in domain)
    assert 125>SETTINGS['charging_bays']*SETTINGS['horizon_slots']*SETTINGS['vehicle_capacity']


def test_alpha_beta_matches_full_minimax(tower):
    city=tower.planner.city(META['start'],META['delivery_stops']);game=RivalGame(city)
    rival=next(p for p in sorted(city.component) if game.distance(city.initial[0],p)==3)
    full=game.choose(city.initial,rival,depth=4,prune=False)
    pruned=game.choose(city.initial,rival,depth=4,prune=True)
    assert full['status']==pruned['status']=='Solved'
    assert full['value']==pruned['value'] and pruned['nodes']<=full['nodes']


def test_dispatcher_strict_schema_and_semantic_boundaries(tower,monkeypatch):
    dispatcher=Dispatcher(tower)
    for tool in dispatcher.tools():
        schema=tool['parameters']
        assert schema['additionalProperties'] is False
        assert set(schema['required'])==set(schema['properties'])
    with pytest.raises(ValueError):dispatcher.execute('invented_tool',{})
    with pytest.raises(ValueError):dispatcher.execute('plan_route',{'vehicle_id':'V999'})
    with pytest.raises(ValueError):dispatcher.execute('plan_route',{'stop_ids':[99]})
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    with pytest.raises(RuntimeError,match='OPENAI_API_KEY'):dispatcher.ask('Query delay risk')


def test_vercel_audit_does_not_write_project_files(monkeypatch,capsys):
    monkeypatch.setenv('VERCEL','1')
    Dispatcher.audit('private prompt',dict(status='Completed',calls=[],artifacts=[{'large':'frames'}],team=STAMP))
    record=json.loads(capsys.readouterr().out)
    assert record['status']=='Completed' and 'artifacts' not in record and 'prompt' not in record


def test_http_without_lifespan_and_argument_validation(tower):
    # Deliberately no `with TestClient`: serverless may omit ASGI lifespan.
    client=TestClient(app)
    assert client.get('/api/health').json()['instance_id']=='6716c2c3'
    response=client.post('/api/risk',json={'target':'Delay','evidence':{'weather':'rain','rush_hour':True}})
    assert response.status_code==200 and 0<response.json()['probability']<1
    assert client.post('/api/plan-route',json={'vehicle_id':'V999'}).status_code==400
    assert client.post('/api/simulate',json={'configuration':'invented'}).status_code==422
    assert client.post('/api/schedule',json={'method':'library_solver'}).status_code==400
    assert client.post('/api/risk',json={'evidence':{'weather':'snow'}}).status_code==422

def test_regenerated_official_city_and_extension():
    import numpy as np
    from oel_core.oel_instance import make_instance,make_project_extension
    ids=['508313','534701','534659']
    metadata,grid=make_instance(ids)
    assert np.array_equal(grid,GRID)
    assert json.loads(json.dumps(metadata))==META
    assert make_project_extension(ids)==SETTINGS


def test_matched_day_records():
    folder=PROJECT/'results'
    summary=json.loads((folder/'experiment_summary.json').read_text())
    days=summary['days_per_configuration']
    for i in range(days):
        rows=[json.loads((folder/'days'/f'C{c}_{i}.json').read_text()) for c in range(3)]
        for key in ('urgent_stops','seed','weather','public_event','fatigue'):
            assert rows[0][key]==rows[1][key]==rows[2][key]
        for c,r in enumerate(rows):
            assert r['configuration']==f'C{c}' and r['seed']==6716+i
            assert r['total']==len(r['parcel_status'])==46
            assert r['delivered']==list(r['parcel_status'].values()).count('Delivered')
            assert r['on_time_rate']==pytest.approx(r['on_time']/46)
            events=[(e['slot'],e['type']) for e in r['events']]
            for e in SETTINGS['disruptions']:
                assert (e['slot'],e['type']) in events
                if c:assert (e['slot'],'reschedule') in events
