# Application milestone verification

Official instance 6716c2c3; Muhammad Saad bin Mazhar (508313), Tooba Akram (534701), Abeeha Noor (534659).

- Python backend: 11 functional tests passed, including independent joint-enumeration agreement with pgmpy, 100,000 handwritten rejection draws, actual route replay with wind/costs, docking, complete daily CSP, capacity/unavailability constraints, Minimax/Alpha-Beta value agreement, dispatcher argument boundaries and HTTP requests without ASGI lifespan.
- TypeScript strict check and Vite production build passed. Vite reports a nonfatal large Three.js bundle warning; pgmpy reports an upstream deprecation warning.
- `pip check` passed. All pinned runtime dependencies resolved to Python 3.12 Linux-compatible wheels; total uncompressed wheel content was approximately 334 MiB, before platform bundling. This is not a deployed function size measurement.
- `python run_all.py --quick` completed actual search/CSP/risk/game and C0/C1/C2 day runs in about 216 seconds. The committed summary is explicitly smoke/partial; single-sample confidence intervals are null.
- Rebuilt local dashboard loaded its real 3D city, 41-parcel daily schedule and risk model without browser console errors. Final UI review is being performed by the user.
- Vercel configuration checked against the official JSON schema; FastAPI entry point, build script, Python version, committed risk model and read-only runtime handling are configured. No Vercel deployment has been performed or verified yet.
- A previous live OpenAI request failed authentication. Local schema/tool checks do not establish successful model behavior. A valid server key and ten recorded live dispatcher evaluations are still required for the semester deliverable.

Remaining: four-feature weight tuning, full 30-game and 10-days-per-configuration campaign, live dispatcher evaluation, final 8–10 page IEEE report with ethics discussion, and demo recording. Do not describe this application milestone as the complete academic submission.
