---
name: verify-trash-lifecycle
description: "Formally verify Laze/Raze soft-delete and restore ordering for one planner row shared by bot _change_trash and UI trash routes. Use when changing bot delete/restore, UI /api/trash restore, state_store soft_delete, or ETag/If-Match behavior around trash."
---

# Verify trash lifecycle (TLA+)

## Property

**Promise:** A bot `DELETE`/`POST .../restore` that sends a stale `If-Match` never flips `deleted_at` or bumps `version`; only a current ETag (or a UI restore, which intentionally has no `If-Match`) may move the row between active and trash; already-in-target-state bot calls are no-ops; default active and trash lists always agree with `deleted_at`.

**Harm if broken:** Planner todos, meals, workouts, InBody, and diary rows can disappear from live views, reappear from trash against a bot’s will, or advance `version` without a real transition—corrupting ETags, audits, and day/week summaries between the UI and bots.

## When to run

Run this check before finishing any change that touches the coverage list below. If those files changed after the sync commit recorded here, treat the model as possibly stale: update it to match the code, re-run, and only then move the sync commit forward.

## Coverage

| Model action | Code |
| --- | --- |
| `BotDelete` / `BotRestore` | `backend/bot_api.py` → `_change_trash` (and `delete_*` / `restore_*` routes that call it for todo, meal, workout, inbody, diary) |
| `BotRefresh` | bot GET of the same row (ETag refresh) |
| `UiSoftDelete` | `backend/state_store.py` → `_save_rows` soft_delete branch used by UI deletes |
| `UiRestore` | `backend/main.py` → `restore_trash` (`POST /api/trash/{type}/{id}/restore`) |

Derived views match default list filters that exclude `deleted_at IS NOT NULL` and `GET /api/trash` that requires it.

## Sync commit

Last confirmed that this model describes the covered code: **`SYNC_COMMIT_PLACEHOLDER`** (replace when creating the commit that adds this skill; after that, agents move it forward only after a passing recheck against the new code).

## Tool and why

**TLA+ / TLC** (pinned `formal/tools/tla2tools.jar`, release **v1.8.0**). The hazard is bad interleaving of bot and UI writers under optimistic concurrency, not a per-input numeric proof about Python itself. No production Python code verifier is in use here; TLC explores every order of the atomic SQLite write steps in a bounded model.

## Bounds and assumptions

- One existing row; `MaxVersion = 5` (`formal/trash-lifecycle/TrashLifecycle.cfg`).
- Each action is one successful SQLite write transaction (`BEGIN IMMEDIATE`); intra-transaction interleaving is out of scope.
- Missing bot `If-Match` (HTTP 428) is omitted; stale vs current ETag is modeled.
- UI soft-delete is modeled only after a successful version guard (stale UI deletes never reach `_save_rows`).
- UI restore has **no** `If-Match` (true to `restore_trash`).
- Not modeled: `Idempotency-Key` replay, `put_diary` / `put_weekly_note` silent restore, permanent delete, tag/routine archive, auth/scopes.

## How to run

From the repo root (PowerShell):

```powershell
.\formal\trash-lifecycle\run-tlc.ps1
```

Needs JDK 17+ on `PATH`. The script downloads the pinned jar into `formal/tools/` if missing. Exit code 0 means the invariants held inside the bound.

Read every TLC result with the pstack **`/statechart`** skill. It turns each invariant violation into the shortest path in plain words, and draws a state chart when the check passes. Do not hard-code `/statechart` CLI flags or paths into this skill; they change by release and machine.

## Spec location

- `formal/trash-lifecycle/TrashLifecycle.tla` — model and invariants `TypeOK`, `ViewConsistent`, `VersionTracksFlips`, `Safety`
- `formal/trash-lifecycle/TrashLifecycle.cfg` — TLC config
- `formal/trash-lifecycle/run-tlc.ps1` — one-command runner

## Tell a real bug from a modeling error

- **Real bug:** A counterexample step sequence is possible in the covered Python (same guards and writes), after you mapped each TLA action back to the functions above. Report it in product terms (bot delete, UI restore, ETag) and do **not** weaken the invariant to make TLC pass.
- **Modeling error:** The counterexample needs a step the code cannot take (e.g. UI soft-delete bypassing the version guard, or bot delete without going through `_require_match`). Fix the model to match the code, re-run, leave the property intact.

## Updating after an intentional change

1. Edit the covered Python.
2. Change `TrashLifecycle.tla` so each action still matches the new guards and writes.
3. Run `.\formal\trash-lifecycle\run-tlc.ps1`.
4. If TLC fails, decide bug vs model using the section above.
5. Only after a pass that you believe matches the code, set **Sync commit** in this file to the new git commit.

## Out of scope (do not pretend this pass covers them)

- `put_diary` restoring trash when `If-Match` is omitted, and `put_weekly_note` restoring a trashed week **without consulting `If-Match` even when present**
- Idempotency key crash windows and concurrent same-key writers
- Multi-row / cross-entity transactions
- Frontend-only queues in `frontend/src/App.tsx`
