from pathlib import Path
import json
import sys
import numpy as np

PROJECT = Path(__file__).resolve().parents[2]
CORE = PROJECT/'oel_core'
for path in (PROJECT, CORE):
    if str(path) not in sys.path:
        sys.path.insert(0,str(path))
from oel_core.engine import City, Rules, MEMBERS, STAMP, TERRAINS, search, replay

DATA = json.loads((PROJECT/'config'/'official_project.json').read_text(encoding='utf-8'))
META = DATA['oel_instance']
SETTINGS = DATA['project_extension']
GRID = np.load(PROJECT/'config'/f"grid_{META['instance_id']}.npy",allow_pickle=False)
RULES = Rules.from_dict(json.loads((CORE/'instance'/'rules.json').read_text(encoding='utf-8')))
COLORS = ['#397d68','#dc8d54','#627fb0','#9b6d9b']
VEHICLES = [dict(id=f'V{i+1}',name=f'Courier {i+1:02}',capabilities=capabilities,
                capacity=SETTINGS['vehicle_capacity'],color=COLORS[i%len(COLORS)])
            for i,capabilities in enumerate(SETTINGS['vehicle_capabilities'])]


def identified(data):
    return dict(data,team=STAMP)


def save_json(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8')
