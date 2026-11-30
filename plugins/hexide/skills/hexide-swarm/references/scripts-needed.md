# Scripts and formulas these skills need

None of these is written. The skills and agents were written first, from run 1's data and notes (owner, 29 Nov 2026). Until a script exists, the step that names it is done by hand and the result must say so. No placeholder script ships.

Each row names its consumer; a script with no consumer is not built.

| # | Script | Does | Consumer |
|---|---|---|---|
| X1 | Proof of completion | Runs the bead's commands, takes the worktree commit lock, commits only the bead's module with the bead id, checks the module is clean, writes the commit id on the bead | `hexide-dev`, step 7 |
| X2 | Plan checks | The checks of `hexide-planning/references/plan-checks.md`, one line per problem, exit 0 only when clean | `hexide-planning`, step 4; `hexide-planner` |
| X3 | Module map | Path to module, module to layer, module to its check commands and its repository; from the build tool's metadata where there is one and from a config file otherwise | X1, X2, X5, X6, the dispatcher (one agent per module) |
| X4 | Wave formula | Pours a wave: dev beads holding briefs, the QA beads with edges from the dev beads, the Hexide report bead, edges to the milestone | the planner (wave 1), `hexide-architect` (later waves) |
| X5 | Request helper | Creates the request bead in the lower module's feature and the requester's follow-up with its edge; refuses a target that is not a lower layer | `hexide-dev`, step 5 |
| X6 | Final-commit check | Lists dirty paths as "owned by no module" or "inside module X, left by bead Y"; after the architect's calls, verifies the build and a clean worktree | `hexide-architect`, step 6 |
| X7 | Architect start | Launches `hex-arch-<wave>` with the wave's inputs; on restart, points it at the wave in progress | the planner, the lead |
| X8 | Build queue | One build or test at a time per worktree | `hexide-dev`, X1 |

Finding beads are written with the project's existing finding-bead template; no new script.

## Changes these need in what exists (first project)

- Bead schemas: a dev bead that carries a brief; request, report, QA-wave, decision and milestone beads; no sanity bead.
- The plan config reader requires per-sprint sanity and QA templates today.
- The plan validator is built on sprint containers; whether a module name can stand as the sprint name is to be checked first.
- Automatic dispatch must know each ready bead's module.

## Order to build (proposal)

1. X3, X1, X8: one dev wave from beads.
2. X4, X5, X6, X7: a complete wave.
3. X2: planning.
