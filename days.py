from backend.tower.instance import STAMP,PROJECT,identified,save_json
from backend.tower.service import ControlTower
from backend.tower.simulation import DaySimulator
import sys

def days(config,count=10):
    print(STAMP,flush=True)
    tower=ControlTower()
    for i in range(count):
        r=DaySimulator(tower.planner,tower.risk).run(6716+i,config,True)
        assert r["total"]==46 and r["on_time"]<=r["delivered"]
        r.pop("frames")
        save_json(PROJECT/"results"/"days"/f"{config}_{i}.json",identified(r))
        print(STAMP,config,i,r["on_time"],round(r["runtime_ms"]/1000),flush=True)

if __name__=="__main__":days(sys.argv[1])
