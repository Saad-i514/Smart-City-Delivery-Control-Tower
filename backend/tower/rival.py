"""Local alternating game with handwritten Minimax and Alpha-Beta."""
from math import inf
from random import Random
from time import perf_counter
from .instance import META,SETTINGS

WEIGHTS=dict(progress=-1.0,safety=2.5,delivered=60.0,mobility=.5)


class RivalGame:
    def __init__(self,city,weights=None,kind=None):
        self.city=city;self.weights=dict(weights or WEIGHTS);self.kind=kind or META['adversary']
        if set(self.weights)!=set(WEIGHTS):raise ValueError('Provide exactly four evaluation features.')
        self.city.prepare_heuristics()

    def distance(self,a,b):
        ar,ac=self.city.point(a);br,bc=self.city.point(b)
        return abs(ar-br)+abs(ac-bc)

    def evaluate(self,state,rival):
        cell,mask,phase,permit=state
        if cell==rival:return -100000.0
        if mask==self.city.goal:return 100000.0
        remaining=[self.city.cell(s) for i,s in enumerate(self.city.stops) if not mask&(1<<i)]
        target=min(remaining,key=lambda p:self.distance(cell,p))
        gap=self.distance(cell,rival)
        safety=gap if self.kind=='chaser' else (self.distance(rival,target) if self.kind=='blocker'
                                               else .5*(gap+self.distance(rival,target)))
        features=dict(progress=self.city.estimate(state,'RTT'),safety=min(8,safety),
                      delivered=mask.bit_count(),mobility=len(self.city._adj[cell]))
        return sum(self.weights[key]*value for key,value in features.items())

    def choose(self,state,rival,depth=None,prune=True,max_nodes=300000):
        depth=META['adversary_search_depth'] if depth is None else depth
        if not 1<=depth<=8:raise ValueError('Game depth must be 1..8.')
        started=perf_counter();nodes=cutoffs=0
        cr,cc=self.city.point(state[0])
        def inside(cell):
            r,c=self.city.point(cell)
            return abs(r-cr)<=3 and abs(c-cc)<=3
        def children(courier,opponent,courier_turn):
            if courier_turn:
                result=[(target,opponent,action,cost,opponent in action[0].cells)
                        for target,cost,action in self.city.successors(courier)
                        if inside(target[0]) and all(inside(c) for c in action[0].cells)]
            else:
                result=[(courier,p,None,0,False) for p in (opponent,*self.city._adj[opponent]) if inside(p)]
                if not result:result=[(courier,opponent,None,0,False)]
            if prune:
                result.sort(key=lambda child:self.evaluate(child[0],child[1]),reverse=courier_turn)
            return result
        class NodeLimit(Exception):
            """A bounded game tree was not fully evaluated."""
        def visit(courier,opponent,left,turn,alpha,beta,captured=False):
            nonlocal nodes,cutoffs
            nodes+=1
            if nodes>max_nodes:raise NodeLimit()
            if captured or courier[0]==opponent:return -100000.0,None
            if courier[1]==self.city.goal:return 100000.0,None
            if left==0:return self.evaluate(courier,opponent),None
            best=-inf if turn else inf;selected=None
            for a,b,action,cost,capture in children(courier,opponent,turn):
                value,_=visit(a,b,left-1,not turn,alpha,beta,capture)
                if (turn and value>best) or (not turn and value<best):
                    best=value;selected=(a,b,action,cost)
                if turn:alpha=max(alpha,best)
                else:beta=min(beta,best)
                if prune and alpha>=beta:cutoffs+=1;break
            return best,selected
        try:
            value,selected=visit(state,rival,depth,True,-inf,inf)
            status='Solved'
        except NodeLimit:
            value=selected=None;status='Node limit'
        return dict(status=status,value=value,choice=selected,nodes=nodes,cutoffs=cutoffs,
                    depth=depth,method='Alpha-Beta' if prune else 'Minimax',
                    runtime_ms=(perf_counter()-started)*1000)

    def rival_reply(self,state,rival):
        return min((rival,*self.city._adj[rival]),key=lambda p:(self.evaluate(state,p),p))


def play_game(planner,seed=6716,depth=None,weights=None,turns=130):
    rng=Random(seed)
    city=planner.city(META['start'],META['delivery_stops'])
    game=RivalGame(city,weights)
    state=city.initial
    nearby=[p for p in city.component if 3<=game.distance(state[0],p)<=5]
    rival=rng.choice(sorted(nearby))
    planner.plan(META['start'],META['delivery_stops'])
    replans=0;slips=nodes=0;cost=0.0;outcome='Draw'
    history=[dict(turn=0,courier=list(city.point(state[0])),rival=list(city.point(rival)),delivered=0,event='Start')]
    for turn in range(1,turns+1):
        result=game.choose(state,rival,depth,True)
        nodes+=result['nodes']
        if result['choice'] is None:break
        target,_,action,charge=result['choice']
        event='Adversarial move'
        if rng.random()<META['slip_probability']:
            alternatives=[edge for edge in city.successors(state) if edge[0]!=target]
            if alternatives:
                target,charge,action=rng.choice(alternatives)
                slips+=1;event='Slip; OEL replanned'
                remaining=[s for i,s in enumerate(city.stops) if not target[1]&(1<<i)]
                if remaining and rival not in action[0].cells:
                    planner.plan(city.point(target[0]),remaining,target[2]);replans+=1
        state=target;cost+=charge
        captured=rival in action[0].cells
        if captured:outcome='Loss'
        elif state[1]==city.goal:outcome='Win'
        else:
            rival=game.rival_reply(state,rival)
            if state[0]==rival:outcome='Loss'
        history.append(dict(turn=turn,courier=list(city.point(state[0])),rival=list(city.point(rival)),
                            delivered=state[1].bit_count(),event=event))
        if outcome!='Draw':break
    return dict(seed=seed,outcome=outcome,cost=cost,slips=slips,replans=replans,nodes=nodes,turns=turn,delivered=state[1].bit_count(),history=history)
