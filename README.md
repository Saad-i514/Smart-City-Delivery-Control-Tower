# Smart City Delivery Control Tower

CS-370 semester project — Muhammad Saad bin Mazhar (508313), Tooba Akram (534701), Abeeha Noor (534659).

A working Python/FastAPI simulator and interactive Three.js dashboard for official instance **6716c2c3**. The instructor generator assigns a 38 × 38 city, four vehicles with capacity seven, 41 daily parcels, 125 stress parcels, eight slots, two depot bays, driver fatigue/public event risk causes, lambda 1.59 and three disruptions. Original metadata is in `config/official_project.json`.

## Run locally

Requires Python 3.12 and Node.js 22.12+ (tested with Node 24).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
.\.venv\Scripts\python.exe launch.py
```

Open http://127.0.0.1:8787. On Linux/macOS use `.venv/bin/python` and `npm`.
The first schedule on a cold process takes longer while real OEL route costs are computed. The 3D city supports orbit, zoom, vehicle selection, terrain picking, route layers, risk shading and recorded day replay.

For frontend development, run `npm.cmd run dev --prefix frontend` alongside `python launch.py`. Vite proxies `/api` to port 8787.

## Deploy on Vercel

1. Import this GitHub repository. Set **Root Directory** to the repository root (`.`), and **Framework Preset** to **FastAPI**. Keep Build Command and Output Directory overrides unset. Commit `pyproject.toml`, `vercel.json`, `requirements.txt` and the pretrained `results/risk_model.json` together.
2. Vercel runs the build script in `pyproject.toml`, compiles the Three.js frontend, and serves it alongside the Python API. Python 3.12 is pinned in `.python-version`; the API function has a 300-second ceiling.
3. Optionally add `OPENAI_API_KEY` as a server environment variable and `OPENAI_MODEL` for an accessible Responses API model (default `gpt-6.1-terra`). Redeploy after changing variables. The rest of the dashboard works without a key.
4. Check `/api/health`, then open `/`. Run a route and a risk query before trying a full simulated day.

The deployment uses the trained count-based Bayesian model; it does not train or write project files on startup. Dispatcher tool outputs update the browser in the same response, so the UI does not depend on consecutive requests reaching the same Python process. Schedules/replays remain browser/session previews, with process-local caches; they are not durable shared fleet records. Dispatcher audits use compact Vercel function logs, while local runs use an ignored JSONL file.

The 300-second ceiling is a bound, not a completion guarantee on every hosting plan. Run full experiment batches locally. This is a classroom simulator; its APIs are public, with bounded arguments and solver budgets. Add authentication and persistent storage before using it as a shared operational service.

Vercel setup follows its [FastAPI deployment documentation](https://vercel.com/docs/frameworks/backend/fastapi).

## OpenAI dispatcher

Copy `.env.example` to `.env` locally, set your key and run `launch.py` again. Nonempty values in this project file override inherited environment values. The key stays on the Python server. Four real tools are exposed: `plan_route`, `simulate`, `reschedule`, `query_risk`. Tool schemas and instance IDs are validated before execution, with bounded model/tool loops. There is no offline imitation of an LLM.

Example requests: “Plan V3 through stops 1 and 3, delivering stop 3 first”, “What is the delay risk in rain during rush hour?”, or “Reschedule from slot 3 with V2 unavailable”. Provider authentication errors are shown as errors. The ten live evaluation cases and their returned arguments are in [dispatcher.json](results/dispatcher.json). Non-risk tools sent an execution acknowledgement to the model during evaluation.

## Implemented algorithms and model choices

- Unchanged OEL search copied into `oel_core/`, with provenance hashes in `docs/oel_provenance.json`; `Planner.plan(start, goals)` and `cost(a,b)` reuse its handwritten A*/RTT search. Wind drift and phase-dependent rush costs are preserved. Docking costs end at the requested cell even when wind would carry a delivery route past it.
- Handwritten alternating Minimax and Alpha-Beta in a 7 × 7 local window, four evaluation features, slips and replanning.
- Handwritten MRV/forward-checking CSP and min-conflicts: capabilities, capacity, time windows, depot bays, OEL round-trip travel budget and fragile-parcel calm departure rule. One load per vehicle per slot is an explicit group assumption. Therefore 2 bays × 8 slots × 7 units gives a 112-unit upper bound, making the generated 125-parcel stress case infeasible under this model. Partial/conflicted outcomes remain visible.
- Six-node Bayesian network learned from **3,000 synthetic OEL-route duration trials**, Laplace-smoothed counts, pgmpy exact inference, handwritten rejection sampling, explaining away and spatial risk-weighted routing. These are simulator measurements, not observations of real deliveries.
- Integrated C0/C1/C2 days with the assigned rush-parcel arrival, V2 breakdown and depot outage; every animation frame is a recorded simulator position.

## Semester results

[10-page IEEE paper](report/tower.pdf) · [Editable LaTeX](report/tower.tex) · [Full results](results/experiment_summary.json) · [Day records](results/days)

The tuned courier won 21 of 30 held-out games. Both schedulers solved the daily load. The stress case exceeded the 112-unit limit under the chosen bay convention. Ten matched days per policy produced 56.52%, 74.78% and 75.00% on-time service for C0, C1 and C2. All paired 95% intervals included zero. The ten live OpenAI requests met the requested-field checks. Two omitted routing preferences were resolved differently from the server default.

## Reproduce

Install the development requirements above and Tectonic on PATH. From the repository root run:

```powershell
.\.venv\Scripts\python.exe run_all.py --live --report
```

This command retrains the network, runs all days, solver comparisons, tuning and games, makes ten paid OpenAI requests using the local server key, and builds the report. Allow several minutes and network access for OpenAI and initial TeX resources. Omit --live to retain the committed transcript. Run python build_report.py to compile the existing records alone. Tables and plots derive from the data. The discussion in report/paper.in describes the published run and needs review after any rerun, especially for timing bounds and model responses. Run python -m pytest -q for functional checks. Use a separate checkout for --quick because it replaces full measurements with smoke records.

The app uses the requested Three.js interface. The brief lists Streamlit, pygame or tkinter, so confirm the interface choice for assessment. The live demo and viva remain with the team.

## Structure

`backend/tower/` owns the API, planner adapter, CSP, rival, Bayesian model, simulator and dispatcher. `frontend/` owns the Three.js UI. `config/` is the official instance, `oel_core/` is the preserved search source, `results/` contains actual data, and `tests/` exercises real algorithms and HTTP boundaries. Secrets, virtual environments, build caches and local dispatcher transcripts are ignored by Git.
