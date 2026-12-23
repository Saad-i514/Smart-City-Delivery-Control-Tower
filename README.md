# Smart City Delivery Control Tower

CS-370 Artificial Intelligence semester project · Official instance **6716c2c3**

**Team** — Muhammad Saad bin Mazhar (508313), Tooba Akram (534701), Abeeha Noor (534659).

Plan deliveries across a 3D city, assign parcels to eligible vehicles, and replay how the fleet responds to wind, traffic, slips, a rival courier, and depot disruptions. The Three.js dashboard calls a FastAPI backend that reuses the handwritten search engine from the open-ended lab. [AI-OEL repository](https://github.com/Saad-i514/AI-OEL)

[Live dashboard](https://smart-city-delivery-control-tower.vercel.app/) · [10-page IEEE report](report/Final_PRoject.pdf) · [Editable LaTeX](report/tower.tex) · [Experiment summary](results/experiment_summary.json)

## Run locally

Requires **Python 3.12** and **Node.js 22.12+**. Run these commands from the semester repository.

~~~powershell
git clone https://github.com/Saad-i514/Smart-City-Delivery-Control-Tower.git
Set-Location Smart-City-Delivery-Control-Tower
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
.\.venv\Scripts\python.exe launch.py
~~~

Open [http://127.0.0.1:8787](http://127.0.0.1:8787). On macOS/Linux, use `cd`, `./.venv/bin/python`, and `npm` in place of the Windows equivalents. The first dashboard load computes the initial schedule and route costs. For frontend development, keep `launch.py` running and start `npm run dev --prefix frontend` in a second terminal. Vite proxies API requests to port 8787.

## Use the dashboard

| View | What it shows |
| --- | --- |
| City and fleet | Orbit and zoom the map, select vehicles, inspect terrain, and toggle route and risk layers. |
| Scheduling | Run the daily or stress case using backtracking or min-conflicts. Inspect assignments, conflicts, and outstanding parcels. |
| Risk | Query delay given evidence such as rain or rush hour. Compare exact inference and rejection sampling. |
| Day replay | Run C0, C1, or C2 with a chosen seed. Scrub through recorded positions, deliveries, and disruptions. |
| Dispatcher | Submit a natural-language request and inspect the proposed arguments and resulting tool trace. |
| Experiments | Review saved campaign results and comparisons. |

### OpenAI dispatcher

Copy `.env.example` to `.env`, set `OPENAI_API_KEY`, and restart `launch.py`. The server reads the key. All other dashboard views work without it. Set `OPENAI_MODEL` if your project uses a different Responses API model. The recorded campaign used `gpt-6.1-terra`. Request schemas, vehicle IDs, stop IDs, and other arguments are validated before tool execution.

| Tool | Example request |
| --- | --- |
| `plan_route` | Plan V3 through stops 1 and 3, delivering stop 3 first. |
| `simulate` | Run C2 with seed 6716 and the assigned disruptions. |
| `reschedule` | Reschedule from slot 3 with V2 unavailable. |
| `query_risk` | What is the probability of a delay in rain during rush hour? |

## Official instance

| Setting | Value |
| --- | --- |
| Map | 38 × 38 grid with depot at (11, 6) |
| Stops | (12, 26), (20, 15), (26, 20), (16, 0) |
| Fleet | Four vehicles, seven units each |
| Special capabilities | V1 and V2 carry hazmat, V3 carries fragile, V4 carries both |
| Workload | 41 daily parcels, 125 stress parcels |
| Schedule | Eight slots, two depot bays, nominal two-slot windows |
| Rival | Chaser, six-ply search, slip probability 0.12 |
| Bayesian risk | Driver fatigue and public event, with risk coefficient 1.59 |
| Disruptions | Five urgent parcels at slot 2, V2 breakdown at slot 3, one-slot depot outage at slot 6 |

Grid coordinates are zero-based `(row, column)`. The dispatcher uses one-based stop IDs and zero-based time slots. [Generated configuration](config/official_project.json) · [OEL source provenance](docs/oel_provenance.json)

## How the system works

1. **Route planning.** `Planner.plan(start, goals)` and `cost(a, b)` reuse OEL A* with the terrain-relaxed heuristic, phase-dependent wind, and rush costs. Docking cost requires the vehicle to end at the requested cell, even if it can cross the cell during wind drift.
2. **Rival search.** A handwritten Minimax and Alpha-Beta search scores alternatives in a 7 × 7 local window. It uses remaining route cost, rival distance, stops delivered, and mobility. Slips can invalidate the planned actions and trigger replanning.
3. **Fleet scheduling.** Minimum remaining values and forward checking drive backtracking. Min-conflicts repairs candidate assignments. The solver checks vehicle capability, load capacity, windows, depot bays, tour cost, and calm departures for fragile cargo.
4. **Delay risk.** A six-node Bayesian network uses Laplace-smoothed counts from 3,000 synthetic duration trials. pgmpy computes exact probabilities and a handwritten rejection sampler estimates them. Risk-aware planning scales entry cost by `1 + 1.59 × P(delay)` for the selected evidence.
5. **Simulation.** C0 uses capability-compatible round-robin assignment and ordinary OEL routing. C1 adds constraint scheduling. C2 adds risk-aware routing to C1. All three encounter the same seeded demand and assigned disruptions for each matched day. The reported total cost uses the same realized charge definition across policies.

## Recorded results

Ten matched days per policy use seeds **6716–6725**. Each day offers 46 orders including the urgent arrivals. Values are means with 95% confidence intervals.

| Policy | On-time deliveries | Total realized cost | Rival interceptions |
| --- | ---: | ---: | ---: |
| C0 | 56.52% [40.66%, 72.38%] | 4,237.47 [2,949.20, 5,525.75] | 2.10 [0.73, 3.47] |
| C1 | 74.78% [57.71%, 91.85%] | 3,986.98 [3,092.43, 4,881.53] | 1.80 [0.42, 3.18] |
| C2 | 75.00% [57.91%, 92.09%] | 3,782.70 [2,962.74, 4,602.65] | 2.10 [1.01, 3.19] |

C2 delivered one more order on time than C1 across 460 orders. The paired C2–C1 interval was **−14.94 to +15.37 percentage points**, so these runs leave the added benefit of risk weighting unresolved. [Integrated results](results/integrated_days.json) · [Individual day records](results/days/)

- **Rival.** 12 calibration games, followed by 21 wins and nine losses in 30 held-out games. At six plies, Alpha-Beta reduced visits from 1,662 to 242 at the reference position and retained the same game value. [Tuning](results/tuning.json) · [Search comparison](results/rival_search.json) · [Games](results/rival_games.json)
- **Scheduling.** Both solvers found feasible assignments for 41 parcels. With one load per vehicle per slot, two bays × eight slots × seven units caps the modeled day at 112. The 125-parcel case records a legal partial backtracking result and a conflicting min-conflicts assignment. [Solver runs](results/csp_comparison.json)
- **Risk.** The exact delay probability in rain at rush hour was 69.17%. Given congestion, rain reduced the inferred probability of a public event from 36.35% to 28.80%, illustrating explaining away. The report compares both sampling budgets and shows a route change to stop 3. [Queries](results/risk_queries.json) · [Route comparison](results/risk_routes.json)
- **Dispatcher.** All ten live requests met the expected tool and required-argument checks, including clarification on invalid IDs. Two requests left risk preference unspecified and the model selected ordinary routing. The evaluation sent acknowledgements for non-risk tool outputs. [Live audit](results/dispatcher.json)

## Reproduce the experiments and report

Install the development requirements above. Put Tectonic on PATH to compile the IEEEtran report. The first compile may download TeX resources. [Tectonic](https://tectonic-typesetting.github.io/)

~~~powershell
# Rebuild only the PDF and figures from the published results.
.\.venv\Scripts\python.exe build_report.py

# Rerun the simulator campaign and compile using the saved dispatcher audit.
.\.venv\Scripts\python.exe run_all.py --report

# Rerun everything, including ten paid OpenAI requests.
.\.venv\Scripts\python.exe run_all.py --live --report

# Run functional tests and the production frontend build.
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd run build --prefix frontend
~~~

Run the full batch locally. Solver limits and model responses can yield different results on a rerun. Tables and figures are generated from the records, while the narrative in `report/paper.in` describes the published campaign. Review it after a new campaign. Use a separate checkout for `--quick` if you want to preserve the full measurements.

## Deploy on Vercel

1. Import this repository with root directory `.` and framework preset **FastAPI**. Leave **Build Command** and **Output Directory** overrides unset.
2. Vercel reads the Python dependencies and FastAPI entry point from `pyproject.toml`, pins Python through `.python-version`, and builds the frontend with the build script in `pyproject.toml`. Keep its dependency list aligned with `requirements.txt`, which is used for the local pip setup.
3. Keep `results/risk_model.json` in the deployment. The backend loads the published model on demand. To enable the dispatcher, add `OPENAI_API_KEY` as a server environment variable and redeploy.
4. Verify `/`, `/api/health`, and `/api/bootstrap` on the deployment. If Vercel returns `500 FUNCTION_INVOCATION_FAILED`, check Runtime Logs for the first exception. A missing `fastapi` import points to the Python dependency installation.

The dashboard receives replay and schedule data in responses. The simulator uses process-local caches and does not provide persistent shared fleet records. [Vercel FastAPI documentation](https://vercel.com/docs/frameworks/backend/fastapi)

## API and repository map

FastAPI exposes an interactive schema at [local /docs](http://127.0.0.1:8787/docs).

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` · `GET /api/bootstrap` | Instance health and initial dashboard data |
| `POST /api/plan-route` · `POST /api/schedule` | Route and fleet assignment requests |
| `POST /api/simulate` · `GET /api/latest-run` | Simulate a day or retrieve the latest run in the current process |
| `POST /api/risk` · `POST /api/risk-map` | Conditional probabilities and spatial risk estimates |
| `POST /api/dispatch` · `GET /api/experiments` | Validated language requests and saved results |

| Path | Contents |
| --- | --- |
| [backend/tower/](backend/tower/) | FastAPI, planner adapter, CSP, rival, risk model, simulation, dispatcher |
| [frontend/](frontend/) | TypeScript and Three.js dashboard |
| [config/](config/) / [oel_core/](oel_core/) | Official instance and preserved OEL planner |
| [results/](results/) | Game, scheduling, risk, day, and dispatcher measurements |
| [report/](report/) | IEEEtran template, LaTeX, plots, and compiled PDF |
| [run_all.py](run_all.py) / [build_report.py](build_report.py) | Experiment orchestration and report generation |
| [tests/](tests/) | Functional checks for real algorithms, matched day records, and HTTP boundaries |

The course brief lists Streamlit, pygame, or tkinter for the interface. This version uses the requested Three.js dashboard. The report explains the modeling assumptions, study limitations, and ethics of applying delay risk to service decisions. [Verification notes](docs/VERIFICATION.md)
