# Semester project instructions

This folder is the Smart City Delivery Control Tower, separate from the completed parent OEL submission.

- Preserve parent OEL source, reports, measurements and environment. Reuse its `engine.py` through the adapter; do not replace or modify it for this project.
- Official instance 6716c2c3 uses four vehicles, capacity seven, 41 daily/125 stress parcels, eight slots, two depot bays, driver_fatigue and public_event risk causes, lambda 1.59, and the three generated disruptions. Keep the generated metadata unchanged.
- All coordinates are zero-based (row, column). Every UI/API export/table/log must include the member stamp from the instructor helper.
- Backend is Python under `backend/tower`; frontend is TypeScript/Three.js under `frontend`. Environment and dependencies live in this folder.
- Core search reuse, Minimax/Alpha-Beta, MRV/forward checking, min-conflicts and rejection sampling must be real implementations. pgmpy is permitted for exact inference, never a substitute for the required handwritten sampling or CSP algorithms.
- OpenAI credentials remain server-side environment variables. Use the Responses API, strict tool schemas, bounded calls and semantic argument validation. Do not label an offline rule-based parser an LLM.
- Never invent benchmark values, model test results, instructor approval, or completed report sections. Record bounded/infeasible results and remaining milestones honestly.
- Follow `README.md` for launch/test/build commands. Tests must exercise the real backend and frontend build, not fixed fixture dashboard metrics.
- Vercel imports `backend.tower.api:app` via `pyproject.toml`, builds the frontend before deployment and uses the committed count-based risk model. Keep runtime initialization independent of ASGI lifespan and deployment startup free of project-file writes.
- Return dispatcher UI artifacts with the original response; do not depend on consecutive requests reaching one process. Caches are process-local and are not durable fleet state. Local JSONL audits are ignored by Git; Vercel writes compact audit records to function logs.
- The full campaign is documented in README. Use run_all.py --live --report for a new campaign including paid model calls. Use build_report.py for existing records. Keep the narrative in report/paper.in consistent with the published results and rerender all ten pages after changes.
