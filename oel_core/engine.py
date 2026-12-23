"""Assigned OEL model. Coordinates are zero-based (row, column).
State = (flat cell, delivered bitmask, phase, express permits remaining).
"""
from __future__ import annotations
from collections import deque
from dataclasses import asdict, dataclass, field, replace
from heapq import heappop, heappush
from itertools import count
import json
import math
from pathlib import Path
from time import perf_counter
import tracemalloc
import numpy as np
from oel_instance import stamp

ROOT = Path(__file__).resolve().parent
MEMBERS = [('Muhammad Saad bin Mazhar', '508313'), ('Tooba Akram', '534701'), ('Abeeha Noor', '534659')]
CMS_IDS = [cms for _, cms in MEMBERS]
STAMP = stamp(MEMBERS)
ALGORITHMS = ['BFS', 'UCS', 'DLS', 'IDS', 'Greedy', 'A*']
HEURISTICS = ['RTT', 'Nearest', 'Farthest', 'NoTree', 'Weighted']
TERRAINS = ('road', 'grass', 'mud', 'ford')
State = tuple[int, int, int, int]

@dataclass(frozen=True)
class Rules:
    """Group modelling choices; the instructor generator supplies twist names only."""
    wind: bool = True
    rush: bool = True
    express: bool = True
    period: int = 6
    rush_phases: tuple[int, ...] = (2, 3)
    rush_multiplier: float = 2.0
    wind_vectors: tuple[tuple[int, int], ...] = ((0, 1), (0, 0), (-1, 0), (0, 0), (0, -1), (0, 0))
    start_phase: int = 0

    def __post_init__(self):
        if type(self.period) is not int or not 1 <= self.period <= 24:
            raise ValueError('Period must be an integer from 1 to 24.')
        if len(self.wind_vectors) != self.period:
            raise ValueError('Provide one wind vector per phase.')
        if any(tuple(v) not in ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0)) for v in self.wind_vectors):
            raise ValueError('Wind must be calm or a single cardinal step.')
        if any(type(p) is not int or not 0 <= p < self.period for p in self.rush_phases):
            raise ValueError('Rush phases must belong to the period.')
        if not math.isfinite(self.rush_multiplier) or not 1 <= self.rush_multiplier <= 20:
            raise ValueError('Rush multiplier must be between 1 and 20.')
        if type(self.start_phase) is not int or not 0 <= self.start_phase < self.period:
            raise ValueError('Start phase must belong to the period.')
        if any(type(v) is not bool for v in (self.wind, self.rush, self.express)):
            raise ValueError('Rule switches must be booleans.')

    @classmethod
    def from_dict(cls, values):
        data = dict(values)
        if 'wind_vectors' in data:
            data['wind_vectors'] = tuple(tuple(v) for v in data['wind_vectors'])
        if 'rush_phases' in data:
            data['rush_phases'] = tuple(data['rush_phases'])
        return cls(**data)

@dataclass(frozen=True, slots=True)
class Move:
    destination: int
    delivered: int
    phase: int
    cells: tuple[int, ...]
    base: float
    surcharge: float
    action: str
    drifted: bool

@dataclass
class City:
    grid: np.ndarray
    costs: tuple[float, ...]
    start: tuple[int, int]
    stops: tuple[tuple[int, int], ...]
    rules: Rules = field(default_factory=Rules)
    instance_id: str = 'custom'

    def __post_init__(self):
        self.grid = np.array(self.grid, copy=True)
        if self.grid.ndim != 2 or not all(1 <= n <= 40 for n in self.grid.shape):
            raise ValueError('Use a 2D grid with dimensions from 1 to 40.')
        if self.grid.dtype.kind not in 'iu' or not np.isin(self.grid, [-1, 0, 1, 2, 3]).all():
            raise ValueError('Grid cells must be integer -1 (wall), or terrain 0..3.')
        self.costs = tuple(float(c) for c in self.costs)
        if len(self.costs) != 4 or any(not math.isfinite(c) or c <= 0 for c in self.costs):
            raise ValueError('Provide four positive finite terrain costs.')
        self.start = tuple(self.start)
        self.stops = tuple(tuple(p) for p in self.stops)
        if not 1 <= len(self.stops) <= 8 or len(set(self.stops)) != len(self.stops):
            raise ValueError('Provide between one and eight distinct stops.')
        self.height, self.width = self.grid.shape
        for p in (self.start, *self.stops):
            if (len(p) != 2 or any(not isinstance(v, (int, np.integer)) for v in p)
                    or not 0 <= p[0] < self.height or not 0 <= p[1] < self.width or self.grid[p] < 0):
                raise ValueError(f'Start/stops must be free grid cells: {p}.')
        self.goal = (1 << len(self.stops)) - 1
        self.stop_bits = {self.cell(p): 1 << i for i, p in enumerate(self.stops)}
        self.cost_map = self.vector_cost_map()
        self.minimum_cost = min(self.costs)
        self._flat_cost = self.cost_map.ravel().tolist()
        self.free = tuple(int(c) for c in np.flatnonzero(self.grid.ravel() >= 0))
        self._adj = {c: tuple(self._physical_neighbors(c)) for c in self.free}
        seen = {self.cell(self.start)}
        queue = deque(seen)
        while queue:
            for neighbor in self._adj[queue.popleft()]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    queue.append(neighbor)
        self.component = frozenset(seen)
        if not all(self.cell(p) in seen for p in self.stops):
            raise ValueError('Every stop must be reachable in the underlying grid.')
        self._moves = {(c, phase): self._build_moves(c, phase) for c in self.component
                       for phase in range(self.rules.period)}
        self._heuristics = None
        self.precompute_ms = 0.0

    def cell(self, p):
        return int(p[0]) * self.width + int(p[1])

    def point(self, cell):
        return divmod(cell, self.width)

    def vector_cost_map(self):
        lookup = np.array(self.costs, dtype=float)
        return np.where(self.grid >= 0, lookup[np.maximum(self.grid, 0)], np.inf)

    def _physical_neighbors(self, cell):
        r, c = self.point(cell)
        for dr, dc in ((-1, 0), (0, 1), (1, 0), (0, -1)):
            nr, nc = r+dr, c+dc
            if 0 <= nr < self.height and 0 <= nc < self.width and self.grid[nr, nc] >= 0:
                yield self.cell((nr, nc))

    @property
    def initial(self) -> State:
        c = self.cell(self.start)
        return c, self.stop_bits.get(c, 0), self.rules.start_phase, int(self.rules.express)

    def _build_moves(self, cell, phase):
        moves = []
        rules = self.rules
        multiplier = rules.rush_multiplier if rules.rush and phase in rules.rush_phases else 1.0
        dr, dc = rules.wind_vectors[phase] if rules.wind else (0, 0)
        for dest in self._adj[cell]:
            cells = [dest]
            r, c = self.point(dest)
            if dr or dc:
                nr, nc = r+dr, c+dc
                if 0 <= nr < self.height and 0 <= nc < self.width and self.grid[nr, nc] >= 0:
                    cells.append(self.cell((nr, nc)))
            delivered = 0
            for visited in cells:
                delivered |= self.stop_bits.get(visited, 0)
            base = sum(self._flat_cost[p] for p in cells)
            r0, c0 = self.point(cell)
            label = {(-1, 0): 'N', (0, 1): 'E', (1, 0): 'S', (0, -1): 'W'}[r-r0, c-c0]
            moves.append(Move(cells[-1], delivered, (phase+1) % rules.period,
                              tuple(cells), base, base*(multiplier-1), label, len(cells) > 1))
        # A sheltered hold takes one tick and costs the cheapest terrain cost.
        moves.append(Move(cell, self.stop_bits.get(cell, 0), (phase+1) % rules.period,
                          (cell,), self.minimum_cost, 0.0, 'WAIT', False))
        return tuple(moves)

    def successors(self, state):
        cell, mask, phase, permit = state
        for move in self._moves[cell, phase]:
            target = (move.destination, mask | move.delivered, move.phase, permit)
            yield target, move.base+move.surcharge, (move, False)
            if permit and move.surcharge > 0:
                yield (target[0], target[1], target[2], 0), move.base, (move, True)

    def prepare_heuristics(self):
        """Handwritten reverse Dijkstra plus Prim on a relaxed terrain metric."""
        if self._heuristics is not None:
            return
        started = perf_counter()
        size = self.grid.size
        distances = []
        for stop in self.stops:
            target = self.cell(stop)
            dist = [math.inf] * size
            dist[target] = 0.0
            heap = [(0.0, target)]
            while heap:
                g, cell = heappop(heap)
                if g != dist[cell]:
                    continue
                # Reverse edge predecessor -> cell charges entry into cell.
                for predecessor in self._adj[cell]:
                    candidate = g+self._flat_cost[cell]
                    if candidate < dist[predecessor]:
                        dist[predecessor] = candidate
                        heappush(heap, (candidate, predecessor))
            distances.append(dist)
        tables = {name: [] for name in ('RTT', 'Nearest', 'Farthest', 'NoTree')}
        for mask in range(self.goal+1):
            remaining = [i for i in range(len(self.stops)) if not mask & (1 << i)]
            if not remaining:
                for rows in tables.values():
                    rows.append([0.0] * size)
                continue
            attached = {remaining[0]}
            tree = 0.0
            while len(attached) < len(remaining):
                weight, dest = min(
                    (min(distances[j][self.cell(self.stops[i])], distances[i][self.cell(self.stops[j])]), j)
                    for i in attached for j in remaining if j not in attached)
                tree += weight
                attached.add(dest)
            nearest = [min(distances[i][c] for i in remaining) for c in range(size)]
            tables['NoTree'].append(nearest)
            tables['RTT'].append([v+tree for v in nearest])
            manhattan = [[(abs(self.point(c)[0]-self.stops[i][0]) +
                           abs(self.point(c)[1]-self.stops[i][1]))*self.minimum_cost
                          for i in remaining] for c in range(size)]
            tables['Nearest'].append([min(v) for v in manhattan])
            tables['Farthest'].append([max(v) for v in manhattan])
        self._heuristics = tables
        self.precompute_ms = (perf_counter()-started)*1000

    def estimate(self, state, heuristic='RTT'):
        self.prepare_heuristics()
        cell, mask, _, _ = state
        if heuristic == 'Zero':
            return 0.0
        if heuristic == 'Weighted':
            return 4.0*self._heuristics['RTT'][mask][cell]
        return self._heuristics[heuristic][mask][cell]

    def to_dict(self):
        return dict(instance_id=self.instance_id, grid=self.grid.tolist(),
                    terrain_cost=dict(zip(TERRAINS, self.costs)), start=list(self.start),
                    delivery_stops=[list(p) for p in self.stops], rules=asdict(self.rules))

    @classmethod
    def from_dict(cls, data):
        return cls(np.array(data['grid']), tuple(data['terrain_cost'][n] for n in TERRAINS),
                   tuple(data['start']), tuple(tuple(p) for p in data['delivery_stops']),
                   Rules.from_dict(data.get('rules', {})), str(data.get('instance_id', 'custom')))


def load_official(rules=None):
    meta = json.loads((ROOT/'instance'/'instance.json').read_text(encoding='utf-8-sig'))
    grid = np.load(ROOT/'instance'/f"grid_{meta['instance_id']}.npy", allow_pickle=False)
    if grid.shape != (meta['grid_size'], meta['grid_size']):
        raise ValueError('Metadata and saved grid dimensions disagree.')
    if rules is None:
        path = ROOT/'instance'/'rules.json'
        rules = Rules.from_dict(json.loads(path.read_text(encoding='utf-8'))) if path.exists() else Rules()
    return City(grid, tuple(meta['terrain_cost'][n] for n in TERRAINS), tuple(meta['start']),
                tuple(tuple(p) for p in meta['delivery_stops']), rules, meta['instance_id'])

@dataclass(slots=True)
class Node:
    state: State
    cost: float
    depth: int
    parent: Node | None
    action: tuple[Move, bool] | None


def search(city, algorithm='A*', heuristic='RTT', *, depth_limit=200,
           max_expansions=150000, memory_mb=128.0, time_limit=20.0, initial=None):
    """Trace peak Python allocations made by search, excluding shared model setup.

    Memory is checked before each expansion: crossing by one expansion is possible.
    Timing includes tracing overhead. A capped failure is never reported as solved.
    """
    if algorithm not in ALGORITHMS or heuristic not in (*HEURISTICS, 'Zero'):
        raise ValueError('Unknown algorithm or heuristic.')
    if (type(max_expansions) is not int or max_expansions < 1
            or type(depth_limit) is not int or depth_limit < 0
            or not math.isfinite(memory_mb) or memory_mb <= 0
            or not math.isfinite(time_limit) or time_limit <= 0):
        raise ValueError('Use positive finite budgets and a nonnegative depth limit.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Search owns its tracer; searches must run sequentially.')
    city.prepare_heuristics()
    start = city.initial if initial is None else initial
    if (not isinstance(start, tuple) or len(start) != 4 or start[0] not in city.component
            or not 0 <= start[1] <= city.goal or not 0 <= start[2] < city.rules.period
            or start[3] not in (0, 1)):
        raise ValueError('Invalid initial state.')
    expanded = generated = iterations = 0
    frontier_peak = 1
    solution = None
    status = 'Exhausted'
    started = perf_counter()
    tracemalloc.start()
    try:
        root = Node(start, 0.0, 0, None, None)
        def stop_reason():
            if tracemalloc.get_traced_memory()[1] > memory_mb*1024**2:
                return 'Memory limit'
            if expanded >= max_expansions:
                return 'Expansion limit'
            if perf_counter()-started > time_limit:
                return 'Time limit'
            return None
        if algorithm in ('DLS', 'IDS'):
            bounds = range(depth_limit+1) if algorithm == 'IDS' else (depth_limit,)
            for bound in bounds:
                iterations += 1
                path = {start}
                stack = [(root, None)]
                cutoff = False
                while stack:
                    frontier_peak = max(frontier_peak, len(stack))
                    node, iterator = stack[-1]
                    if node.state[1] == city.goal:
                        solution, status = node, 'Solved'
                        break
                    status = stop_reason() or 'Exhausted'
                    if status != 'Exhausted':
                        break
                    if iterator is None:
                        if node.depth == bound:
                            cutoff = True
                            path.remove(node.state)
                            stack.pop()
                            continue
                        expanded += 1
                        iterator = iter(city.successors(node.state))
                        stack[-1] = node, iterator
                    edge = next(iterator, None)
                    if edge is None:
                        path.remove(node.state)
                        stack.pop()
                    else:
                        target, cost, action = edge
                        generated += 1
                        if target not in path:
                            child = Node(target, node.cost+cost, node.depth+1, node, action)
                            path.add(target)
                            stack.append((child, None))
                if solution or status not in ('Exhausted', 'Depth cutoff'):
                    break
                if not cutoff:
                    status = 'Exhausted'
                    break
                status = 'Depth cutoff'
        else:
            serial = count()
            weighted = algorithm in ('UCS', 'A*')
            heap_mode = algorithm in ('UCS', 'A*', 'Greedy')
            frontier = [(0.0, next(serial), root)] if heap_mode else deque([root])
            best = {start: 0.0}
            while frontier:
                frontier_peak = max(frontier_peak, len(frontier))
                node = heappop(frontier)[2] if heap_mode else frontier.popleft()
                if weighted and node.cost != best[node.state]:
                    continue
                if node.state[1] == city.goal:
                    solution, status = node, 'Solved'
                    break
                status = stop_reason() or 'Exhausted'
                if status != 'Exhausted':
                    break
                expanded += 1
                for target, cost, action in city.successors(node.state):
                    generated += 1
                    candidate = node.cost+cost
                    if target in best and (not weighted or candidate >= best[target]):
                        continue
                    best[target] = candidate
                    child = Node(target, candidate, node.depth+1, node, action)
                    if heap_mode:
                        priority = candidate if weighted else 0.0
                        if algorithm != 'UCS':
                            priority += city.estimate(target, heuristic)
                        heappush(frontier, (priority, next(serial), child))
                    else:
                        frontier.append(child)
        peak_bytes = tracemalloc.get_traced_memory()[1]
        elapsed_ms = (perf_counter()-started)*1000
        route, actions = [], []
        node = solution
        while node is not None:
            route.append(node.state)
            if node.action is not None:
                actions.append(node.action)
            node = node.parent
        route.reverse()
        actions.reverse()
    finally:
        tracemalloc.stop()
    return dict(algorithm=algorithm, heuristic=heuristic, status=status,
                cost=solution.cost if solution else None, expanded=expanded, generated=generated,
                runtime_ms=elapsed_ms, peak_bytes=peak_bytes, frontier_peak=frontier_peak,
                steps=solution.depth if solution else None, iterations=iterations,
                route=route, actions=actions)


def replay(city, result):
    """Independently check returned edges and recompute their costs for UI/tests."""
    if not result['route']:
        return []
    state = result['route'][0]
    records = [dict(step=0, state=state, cost=0.0, action='START', cells=[state[0]])]
    total = 0.0
    for number, (expected, action) in enumerate(zip(result['route'][1:], result['actions']), 1):
        matches = [(s, cost, a) for s, cost, a in city.successors(state) if s == expected and a == action]
        if len(matches) != 1:
            raise AssertionError('Invalid route transition.')
        state, cost, (move, used) = matches[0]
        total += cost
        records.append(dict(step=number, state=state, cost=total,
                            action=move.action+(' + express' if used else '')+(' + drift' if move.drifted else ''),
                            cells=list(move.cells)))
    if state[1] != city.goal or not math.isclose(total, result['cost']):
        raise AssertionError('Incorrect route cost or incomplete deliveries.')
    return records


def with_rules(city, **changes):
    return City(city.grid, city.costs, city.start, city.stops, replace(city.rules, **changes), city.instance_id)
