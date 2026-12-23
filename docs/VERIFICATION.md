# Application milestone verification

Official instance 6716c2c3; Muhammad Saad bin Mazhar (508313), Tooba Akram (534701), Abeeha Noor (534659).

- Python backend: 13 functional tests passed, including independent joint-enumeration agreement with pgmpy, 100,000 handwritten rejection draws, actual route replay with wind/costs, docking, complete daily CSP, capacity/unavailability constraints, Minimax/Alpha-Beta value agreement, dispatcher argument boundaries and HTTP requests without ASGI lifespan.
- TypeScript strict check and Vite production build passed. Vite reports a nonfatal large Three.js bundle warning; pgmpy reports an upstream deprecation warning.
- `pip check` passed. All pinned runtime dependencies resolved to Python 3.12 Linux-compatible wheels; total uncompressed wheel content was approximately 334 MiB, before platform bundling. This is not a deployed function size measurement.
- Regenerating the instructor grid, OEL metadata and project extension with IDs 508313, 534701 and 534659 produced identical values.
- The full report uses 12 calibration games, 30 held-out games, four CSP comparisons, 3,000 training trials, three inference queries at both budgets, ten matched days per policy, and ten real OpenAI requests. The evaluator returns only acknowledgements for non-risk operations.
- The current campaign separates urgent arrivals from motion randomness and enforces earliest windows in C0. The original smoke comparison used different rules and is superseded. The retained results/first_day.json is an earlier UI replay only. The paper uses results/days/ exclusively.
- Run python build_report.py with Tectonic to verify the matched inputs and ten identified pages. No cloud deployment verification is implied.
