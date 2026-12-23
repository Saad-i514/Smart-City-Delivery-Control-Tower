"""Local HTTP API for the Three.js control tower."""
from contextlib import asynccontextmanager
from threading import RLock
from types import SimpleNamespace
from fastapi import FastAPI,HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from .instance import PROJECT,STAMP,identified
from .service import ControlTower
from .dispatcher import Dispatcher,StrictModel,PlanArguments,SimulateArguments,RiskArguments,Evidence

_initialization_lock=RLock()
_runtime=None

def runtime():
    """Initialize on first request too: serverless adapters may omit lifespan."""
    global _runtime
    with _initialization_lock:
        if _runtime is None:
            tower=ControlTower()
            _runtime=SimpleNamespace(tower=tower,dispatcher=Dispatcher(tower),lock=RLock())
        return _runtime

@asynccontextmanager
async def lifespan(app):
    print(STAMP,flush=True)
    runtime()
    yield

app=FastAPI(title='Smart City Delivery Control Tower',version='0.1.0',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=['http://127.0.0.1:5173','http://localhost:5173'],
                   allow_methods=['GET','POST'],allow_headers=['Content-Type'])

class ScheduleRequest(StrictModel):
    method:str='backtracking'
    size:str='daily'
    seed:int=Field(6716,ge=0,le=4294967295)

class DispatchRequest(StrictModel):
    message:str=Field(min_length=1,max_length=2000)

class RiskMapRequest(StrictModel):
    phase:int=Field(0,ge=0,le=5)
    evidence:Evidence=Field(default_factory=Evidence)

@app.get('/api/health')
def health():
    return identified(dict(status='ready',instance_id='6716c2c3'))

@app.get('/api/bootstrap')
def bootstrap():
    with runtime().lock:return runtime().tower.bootstrap(runtime().dispatcher)

@app.post('/api/plan-route')
def plan_route(request:PlanArguments):
    try:
        with runtime().lock:
            values=request.model_dump();values['evidence']=request.evidence.binary()
            return runtime().tower.route(**values)
    except ValueError as error:raise HTTPException(400,str(error)) from None

@app.post('/api/schedule')
def schedule(request:ScheduleRequest):
    if request.method not in ('backtracking','min_conflicts') or request.size not in ('daily','stress'):
        raise HTTPException(400,'Choose a supported scheduling method and scenario size.')
    with runtime().lock:return runtime().tower.schedule(**request.model_dump())

@app.post('/api/simulate')
def simulate(request:SimulateArguments):
    with runtime().lock:return runtime().tower.simulate(**request.model_dump())

@app.get('/api/latest-run')
def latest_run():
    if runtime().tower.last_run is None:raise HTTPException(404,'No day has been simulated yet.')
    return runtime().tower.last_run

@app.post('/api/risk')
def query_risk(request:RiskArguments):
    try:
        with runtime().lock:return runtime().tower.query_risk(request.target,request.evidence.binary(),request.samples)
    except ValueError as error:raise HTTPException(400,str(error)) from None

@app.post('/api/risk-map')
def risk_map(request:RiskMapRequest):
    with runtime().lock:
        evidence=request.evidence.binary();evidence.setdefault('RushHour',int(request.phase in (2,3)))
        return identified(dict(grid=runtime().tower.risk.spatial(request.phase,evidence).tolist(),
                               probability=runtime().tower.risk.exact('Delay',evidence)))

@app.post('/api/dispatch')
def dispatch(request:DispatchRequest):
    try:
        with runtime().lock:return runtime().dispatcher.ask(request.message)
    except (ValueError,RuntimeError) as error:raise HTTPException(400,str(error)) from None

@app.get('/api/experiments')
def experiments():
    import json
    path=PROJECT/'results'/'experiment_summary.json'
    return identified(json.loads(path.read_text())) if path.exists() else identified(dict(status='Not run',results=[]))

front=PROJECT/'frontend'/'dist'
if front.exists():app.mount('/',StaticFiles(directory=front,html=True),name='dashboard')
