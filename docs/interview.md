# Code review and interview notes

These are implementation facts to verify in the code, not a script about personal
experience. Explain each decision in your own words and practise changing it.

| Question | Implementation and reasoning |
| --- | --- |
| How are assignments represented? | [`solver._build_model`](../src/shift_solver/solver.py) creates an OR-Tools binary variable for each eligible worker–shift pair. A value of one assigns that worker. Summing decisions counts filled positions. |
| How are hard constraints enforced? | Eligibility requires skills and availability for the whole shift. The model limits staffing, overlapping assignments and total worker minutes. Pair keys prevent duplicates. [`validation.py`](../src/shift_solver/validation.py) separately checks the same domain rules against actual output. |
| Why does coverage come first? | A schedule retaining many pairs can still leave replaceable positions empty. [`recovery.py`](../src/shift_solver/recovery.py) first maximises coverage, fixes the achieved count, then maximises original pairs. It does not trade away coverage for stability. |
| How does recovery differ from fresh scheduling? | Fresh scheduling ignores original assignments. Recovery uses them for fallback, hints, a second objective and independent change metrics. Both reuse the same hard-constraint builder. |
| Why a separate validator? | A constraint omitted or incorrectly encoded could produce an invalid solver result. Direct domain checks provide a separate defence, including shortage and change calculations. They establish feasibility, not global optimality. |
| What happens at a time limit? | [`solver._solve_model`](../src/shift_solver/solver.py) preserves CP-SAT's status. Unknown is not infeasible and has no returned schedule. Recovery can return valid original survivors with no proof flags. The two stages share a budget; retention may be unproven. |
| Why did large benchmarks underperform? | [`SS-006`](benchmarks/README.md) records model-building/validation overhead and coverage-stage unknowns under five-second budgets. Fresh CP-SAT was unknown in 28/30 large cases. Recovery's survivor fallback was valid but lost coverage against greedy in 22/30. Stress was blocked by execution/resource bounds. These are measured outcomes, not universal complexity claims. |
| How does approval handle races? | [`persistence.approve_proposal`](../src/shift_solver/persistence.py) locks the period row inside a caller-owned transaction, checks revisions and source, then changes one active-version pointer. A competing stale approval fails; a transaction failure rolls back. |
| How do input revisions protect proposals? | Editing the validated problem increments the period revision. A proposal captures that revision; later approval rejects an out-of-date capture. The revision is checked around computation without holding a transaction through the solve. |
| How does the frontend know API types? | [`export_openapi.py`](../scripts/export_openapi.py) exports the real FastAPI schema; openapi-typescript generates [`generated.ts`](../frontend/src/api/generated.ts). CI regenerates and checks drift. Required initial/recovery `kind` values narrow response types. Types do not replace runtime validation. |
| Which code is custom? | OR-Tools provides CP-SAT search; Pydantic validates schemas; SQLAlchemy/Psycopg handle database access; FastAPI and React provide frameworks. Custom code defines constraints/objective sequencing, disruptions, validation, pair metrics, revisions/approval, UI workflows and benchmark methodology. |
| How is the app packaged? | [`containers/`](../containers) contains frozen-lock multi-stage builds. [`compose.yaml`](../compose.yaml) gates API startup on migration completion and proxies same-origin browser requests through Nginx. Local-only, unauthenticated deployment is a deliberate limit. |

Small exercise: add one fictional worker/shift to a tiny problem, enumerate the
feasible pair sets by hand, and predict coverage plus retained/removed/added pairs
after an absence. Run the CLI and validator, then explain any difference before
reading the solver implementation. Do not add a new objective for the exercise.
