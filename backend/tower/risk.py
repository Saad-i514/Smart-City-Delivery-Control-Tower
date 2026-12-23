"""Learned discrete delivery-delay network and handwritten rejection sampling."""
from itertools import product
from math import erf,sqrt
from random import Random
import csv
import numpy as np
from .instance import GRID,META,PROJECT,SETTINGS,STAMP,save_json

NODES=['Weather','RushHour','DriverFatigue','PublicEvent','Congestion','Delay']
PARENTS={
    'Weather':[], 'RushHour':[], 'DriverFatigue':[], 'PublicEvent':[],
    'Congestion':['Weather','RushHour','PublicEvent'],
    'Delay':['Weather','RushHour','Congestion','DriverFatigue'],
}
EDGES=[(parent,node) for node in NODES for parent in PARENTS[node]]


class RiskModel:
    def __init__(self,planner):
        self.planner=planner
        self.probabilities={}
        self.counts={}
        self.sample_count=0
        self._queries={}
        self.inference=None

    def train(self,count=3000,seed=6716):
        if count<2000:
            raise ValueError('Risk training requires at least 2,000 simulator trials.')
        rng=Random(seed)
        counts={node:np.zeros((2,2**len(PARENTS[node])),dtype=int) for node in NODES}
        records=[]
        # These base routes are real calls to the OEL planner and reused across
        # delivery trials. Noise and causal coefficients are explicit simulator
        # assumptions, not probabilities claimed to come from observed city data.
        legs={(i,phase):max(1.0,self.planner.cost(META['start'],stop,phase))
              for i,stop in enumerate(META['delivery_stops']) for phase in range(6)}
        for trial in range(count):
            phase=rng.randrange(6)
            weather=int(rng.random()<.28)
            rush=int(phase in (2,3))
            fatigue=int(rng.random()<.23)
            public=int(rng.random()<.16)
            congestion=int(rng.random()<min(.95,.06+.20*weather+.30*rush+.40*public))
            base=legs[rng.randrange(len(META['delivery_stops'])),phase]
            duration=base*(1+.10*weather+.43*congestion+.23*fatigue+.05*rush+rng.gauss(0,.105))
            late=int(duration>1.32*base)
            row=dict(zip(NODES,(weather,rush,fatigue,public,congestion,late)))
            for node in NODES:
                column=self.column(node,row)
                counts[node][row[node],column]+=1
            records.append(dict(trial=trial,base_cost=base,simulated_duration=duration,**row,Team=STAMP))
        self.counts={node:values.tolist() for node,values in counts.items()}
        self.probabilities={node:((values+1)/(values.sum(axis=0,keepdims=True)+2)).tolist()
                            for node,values in counts.items()}
        self.sample_count=count
        self._construct_exact()
        folder=PROJECT/'results'
        folder.mkdir(exist_ok=True)
        with (folder/'risk_training.csv').open('w',encoding='utf-8-sig',newline='') as file:
            writer=csv.DictWriter(file,fieldnames=list(records[0]))
            writer.writeheader();writer.writerows(records)
        save_json(folder/'risk_model.json',self.describe())
        return self

    def load(self):
        import json
        data=json.loads((PROJECT/'results'/'risk_model.json').read_text())
        self.probabilities=data['probabilities'];self.counts=data['counts']
        self.sample_count=data['sample_count']
        if self.sample_count<2000 or set(self.probabilities)!=set(NODES):
            raise ValueError('Saved risk model is incomplete.')
        self._construct_exact()
        return self

    def _construct_exact(self):
        from pgmpy.models import DiscreteBayesianNetwork
        from pgmpy.factors.discrete import TabularCPD
        from pgmpy.inference import VariableElimination
        model=DiscreteBayesianNetwork(EDGES)
        cpds=[]
        for node in NODES:
            parents=PARENTS[node]
            kwargs=dict(evidence=parents,evidence_card=[2]*len(parents)) if parents else {}
            cpds.append(TabularCPD(node,2,self.probabilities[node],
                         state_names={n:[0,1] for n in [node,*parents]},**kwargs))
        model.add_cpds(*cpds)
        if not model.check_model():
            raise ValueError('Learned probability tables are inconsistent.')
        self.inference=VariableElimination(model)
        self._queries.clear()

    @staticmethod
    def column(node,values):
        index=0
        for parent in PARENTS[node]:
            index=index*2+int(values[parent])
        return index

    @staticmethod
    def validate(target,evidence):
        if target not in NODES or any(n not in NODES or type(v) is not int or v not in (0,1) for n,v in evidence.items()):
            raise ValueError('Use known Bayesian nodes and binary integer evidence.')

    def exact(self,target='Delay',evidence=None):
        evidence={k:v for k,v in (evidence or {}).items() if v is not None}
        self.validate(target,evidence)
        if target in evidence:
            return float(evidence[target])
        key=(target,tuple(sorted(evidence.items())))
        if key not in self._queries:
            answer=self.inference.query([target],evidence=evidence,show_progress=False)
            self._queries[key]=float(answer.values[1])
        return self._queries[key]

    def rejection(self,target,evidence,samples,seed=6716):
        self.validate(target,evidence)
        if not 1<=samples<=100000:
            raise ValueError('Sampling count must be between 1 and 100,000.')
        rng=Random(seed);accepted=positive=0
        for _ in range(samples):
            row={}
            for node in NODES:
                p=self.probabilities[node][1][self.column(node,row)]
                row[node]=int(rng.random()<p)
            if all(row[node]==value for node,value in evidence.items()):
                accepted+=1;positive+=row[target]
        return dict(probability=positive/accepted if accepted else None,accepted=accepted,drawn=samples,
                    effective_fraction=accepted/samples)

    def spatial(self,phase,evidence):
        allowed={k:int(v) for k,v in evidence.items() if k in NODES and v is not None and k!='Delay'}
        allowed.setdefault('RushHour',int(phase in (2,3)))
        rows,cols=np.indices(GRID.shape)
        busy=(abs(cols-20)<=2)&(rows>=8)&(rows<=28)
        if allowed.get('PublicEvent')==1:
            r,c=META['delivery_stops'][0]
            busy |= abs(rows-r)+abs(cols-c)<=7
        low=dict(allowed);high=dict(allowed)
        low.setdefault('Congestion',0);high.setdefault('Congestion',1)
        return np.where(busy,self.exact('Delay',high),self.exact('Delay',low))

    def describe(self):
        return dict(nodes=NODES,edges=EDGES,parents=PARENTS,probabilities=self.probabilities,
                    counts=self.counts,sample_count=self.sample_count,smoothing='Laplace alpha=1',
                    extra_causes=SETTINGS['bn_extra_causes'],team=STAMP,
                    simulator_note='Synthetic OEL-route delivery-duration trials; not real observed delivery data.')
