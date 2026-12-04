# Laze/Raze

Laze/Raze is a Korean-language planner with daily, weekly, monthly, and component-gallery views. The frontend uses React 19, Vite, TypeScript, and Astryx Core. FastAPI stores planner records in the local `data/planner.sqlite3` database using SQLAlchemy and Alembic. `data/planner.json` is a one-time migration source and is not written by the database-backed API.

## Setup

Create the backend environment with the installed Python 3.13 interpreter and install the dependencies:

```powershell
C:\Python313\python.exe -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Install frontend dependencies and build the React app:

```powershell
cd frontend
npm install
npm run build
```

Vite proxies `/api` to `http://127.0.0.1:8789`, the operator-managed SQLite service backed by `data/planner.sqlite3`. To use a separate local backend during development, change the Vite proxy target to an available port and start `uvicorn backend.main:app` from the repository root on that same port.

### One-time JSON migration

Before the first database-backed server start, create and verify the SQLite database from the existing JSON file:

```powershell
.venv\Scripts\python.exe scripts\migrate_planner_json.py
```

To include an active-page snapshot exported from Notion before the first import, pass it explicitly:

```powershell
.venv\Scripts\python.exe scripts\migrate_planner_json.py --notion-snapshot data\notion-2026-active.json
```

The command writes timestamped backups of `planner.json`, the Notion snapshot, and media, imports into a staging database, checks row counts and SQLite integrity, then renames the verified database to `data/planner.sqlite3`. It refuses to overwrite an existing database. The snapshot must include active-page URL lists for TODO, project, health, and diary sources; pages absent from those lists are skipped, so archived and trash pages are not imported. Records are selected by their 2026 date in KST; TODO `생각/메모` pages become diary notes, and daily routine checkboxes become routine logs. Existing records with matching Notion IDs are kept so the import fills missing rows without overwriting edits made in Laze/Raze. Keep `planner.json` and its backups until the new server and UI have been reviewed. On later starts, Alembic applies pending migrations automatically. The server refuses startup when `planner.json` exists but the SQLite database has not been migrated.

Alembic has no default database URL. For direct CLI use, pass `-x db_url=sqlite:///...` or set `LAZE_DATABASE_PATH`; the app's `run_migrations()` supplies the URL from its configured database. `/api/reset` is disabled unless the server has `LAZE_ALLOW_RESET=1`, and an enabled request must include `{"confirm":"RESET-ALL-DATA"}`. An allowed reset first writes a consistent SQLite backup under `data/backups/`.

FastAPI exposes the generated OpenAPI reference at `/docs`, `/redoc`, and `/openapi.json`. Bot routes live under `/api/bot/v1`; they accept only scoped `X-Laze-Token` tokens and resource-level writes. Create or rotate one after migration:

```powershell
.venv\Scripts\python.exe scripts\manage_bot_tokens.py create health-coach --scope read:summary --scope read:health --scope write:meals --scope write:workouts
.venv\Scripts\python.exe scripts\manage_bot_tokens.py revoke health-coach
```

The create command prints the secret once. Store it in the bot's secret store. To rotate, run `create` again for the same name and replace the stored value; to revoke without replacement, use `revoke`.

## Bot API v1

Every /api/bot/v1 route requires X-Laze-Token. Missing or invalid tokens return 401; a valid token without the route scope returns 403. The available scopes are read:summary, read:todos, read:health, write:todos, write:meals, write:workouts, read:routines, write:routines, read:inbody, write:inbody, write:health_weeks, write:weekly_notes, read:diary, and write:diary.

| Method and path | Scope | Body or behavior |
| --- | --- | --- |
| GET /api/bot/v1/routines | read:routines | Active routines with zero-based order matching the UI order |
| GET /api/bot/v1/routine-logs?from=YYYY-MM-DD&to=YYYY-MM-DD | read:routines | Inclusive per-day/per-routine states; range is limited to 93 days |
| PUT /api/bot/v1/routines/{routine_id}/logs/{date} | write:routines | {"done": true} or {"done": false} |
| GET /api/bot/v1/inbody?from=YYYY-MM-DD&to=YYYY-MM-DD; GET /api/bot/v1/inbody/{id} | read:inbody | List or read a record; date filters are optional |
| POST /api/bot/v1/inbody | write:inbody | date, optional time, title, content, comment, optional metrics (weightKg, muscleKg, fatPct), optional externalId |
| PATCH /api/bot/v1/inbody/{id} | write:inbody | Only supplied fields; send the current ETag in If-Match |
| GET /api/bot/v1/health-weeks?from=YYYY-Www&to=YYYY-Www; GET /api/bot/v1/health-weeks/{week} | read:health | Read weekly summary and comment |
| PUT /api/bot/v1/health-weeks/{week} | write:health_weeks | Upsert {"summary": "...", "comment": "..."} |
| GET /api/bot/v1/weekly-notes/{week} | read:summary | Read weekly content; GET /week?week=YYYY-Www also includes weeklyNote |
| PUT /api/bot/v1/weekly-notes/{week} | write:weekly_notes | Upsert {"content": "..."} |
| GET /api/bot/v1/diary?from=YYYY-MM-DD&to=YYYY-MM-DD; GET /api/bot/v1/diary/{date} | read:diary | Read diary entries; a date response contains an entries array |
| PUT /api/bot/v1/diary/{date} | write:diary | Create or replace this bot's markdown entry using {"content": "..."} |
| PATCH /api/bot/v1/diary/{date} | write:diary | Partially update this bot's entry using {"content": "..."} and If-Match |

Example writes (the placeholder token should stay in a secret store):

```http
PUT /api/bot/v1/routines/routine_123/logs/2026-12-03
X-Laze-Token: <token>
Idempotency-Key: routine-2026-12-03
Content-Type: application/json

{"done":true}

POST /api/bot/v1/inbody
X-Laze-Token: <token>
Idempotency-Key: inbody-2026-12-03
Content-Type: application/json

{"date":"2026-12-03","title":"checkup","metrics":{"weightKg":70.4,"fatPct":21.2},"externalId":"coach:inbody:2026-12-03"}

PUT /api/bot/v1/health-weeks/2026-W49
X-Laze-Token: <token>
Idempotency-Key: health-week-2026-W49
Content-Type: application/json

{"summary":"Walked regularly","comment":"Rested well"}

PUT /api/bot/v1/weekly-notes/2026-W49
X-Laze-Token: <token>
Idempotency-Key: weekly-note-2026-W49
Content-Type: application/json

{"content":"Plan next week"}

PUT /api/bot/v1/diary/2026-12-03
X-Laze-Token: <token>
Idempotency-Key: diary-2026-12-03
Content-Type: application/json

{"content":"## Daily note\nMarkdown is preserved."}
```

Week keys use ISO week format YYYY-Www (for example, 2026-W49); from and to are inclusive ISO week keys. Diary storage allows multiple entries per date. Bot PUT and PATCH address one stable entry per bot token and date, so other entries for the same day remain intact. Routines are ordered by created_at, then id, matching the UI's stored order.

All bot writes accept Idempotency-Key; a repeated key and identical request replays the original response. Existing-record PATCH requests and routine/weekly PUT requests require the current ETag in If-Match (428 if missing, 412 if stale). Diary PUT checks If-Match when supplied for an existing entry. InBody externalId is unique per bot source; conflicting content returns 409. Audit rows record the bot token name and changed field names only. Bot DELETE moves records to the trash; permanent deletion is not exposed. The bot API does not accept media uploads or a write:media scope.

### Trash and Todo kind

`DELETE /api/bot/v1/{todos|meals|workouts|inbody|diary}/{id}` moves a record to the trash and returns the updated item, including `deletedAt`. `POST` to the same path plus `/restore` restores it and returns the item with `deletedAt` cleared. Both use the resource's existing write scope (`write:todos`, `write:meals`, `write:workouts`, `write:inbody`, or `write:diary`); no scope was added. Both require `If-Match` and support `Idempotency-Key`; a missing `If-Match` returns 428 and a stale value returns 412. Repeating delete on an item already in the trash, or restore on an active item, returns 200 with the unchanged item and does not add an audit row.

List and item reads exclude trashed records by default. Add `?includeDeleted=true` to include them; trashed item reads otherwise return 404. Day and week summaries continue to omit trashed records. Delete and restore changes add `audit_log` rows with action `delete` or `restore` and the bot token actor.

Todos expose `kind`, which is `schedule` or `task` and defaults to `task`. The migration maps `source_metadata.notionKind == "일정"` to `schedule`; all other values map to `task`. The Notion importer keeps `높음` as the important flag and does not treat it as a schedule.

The UI trash screen uses `GET /api/trash` and restores with `POST /api/trash/{todo|meal|workout|inbody|diary}/{id}/restore`. Existing UI delete actions move records to the trash and write audit rows with actor type `ui`.

The read-only UI endpoint GET /api/bot-tokens returns token names, scopes, lifecycle timestamps, and revocation state. It never returns token values, hashes, prefixes, or IDs.

## Data and dates

`backend/main.py` exposes the planner REST API and serves `frontend/dist` with an SPA fallback. All generated timestamps and the current-time indicator use Asia/Seoul (KST). Diary API payloads use `{ "content": "..." }` and persist as the compatible `diaries[date].text` field. Weekly notes use the same content mapping.

The SQLite database, migration backups, and media are local application data and are excluded from Git. `/api/reset` can restore the Korean sample centered on November 30, 2026 only when explicitly enabled and confirmed as described above. `/api/state` remains a UI compatibility read; whole-state `PUT /api/state` is disabled.

Planner state uses `schemaVersion: 3`. Todo classification uses reusable `tags` with `tagIds` and `primaryTagId`; the one-time migration converts the former categories to tags. Routines remain separate and have no tags.

## Health records API

The one-shot SQLite importer accepts `planner.json` with `schemaVersion: 3`; it refuses older or unknown shapes rather than guessing. Health collections, routine history, photos metadata, source IDs, and preferences are imported in one transaction. Routines remain separate from todo tags.

Meals, workouts, and InBody records use separate collections and share `id`, `date` (KST `YYYY-MM-DD`), `time` (`HH:MM` or `null`), `title`, `content`, `comment`, `photos` (`{id, url, name}`), `externalId`, `source`, `createdAt`, and `updatedAt`. Meals add `mealType` (`아침`, `점심`, `저녁`, `간식`) and `kcal` (`0`–`5000` or `null`). Workouts add `status` (`예정`, `완료`, `스킵`) and `workoutKind` (`와드`, `기타`). InBody records are text-first and may include `metrics` with `weightKg`, `muscleKg`, or `fatPct`.

| Method and path | Use |
| --- | --- |
| `GET /api/meals?date=YYYY-MM-DD` or `?from=YYYY-MM-DD&to=YYYY-MM-DD` | List meals by date or inclusive date range |
| `POST /api/meals` | Create a meal; a repeated non-null `externalId` updates that record and returns `200` |
| `PATCH /api/meals/{id}` · `DELETE /api/meals/{id}` | Edit or remove a meal |
| `GET`, `POST /api/workouts` · `PATCH`, `DELETE /api/workouts/{id}` | Workout CRUD; `GET` also accepts `date`, `from`, `to`, and `status` filters |
| `GET`, `POST /api/inbody` · `PATCH`, `DELETE /api/inbody/{id}` | InBody CRUD; `GET` accepts `date`, `from`, and `to` filters |
| `GET`, `PUT /api/health-weeks/{YYYY-Www}` | Read or replace an ISO-week summary (`summary`, `comment`); weeks begin Monday in KST |
| `GET /api/health-overview?week=YYYY-Www` | Return the baseline, seven daily kcal totals, that week's meals/workouts/InBody entries, and `healthWeek` summary |
| `POST /api/media` · `GET /media/{random-file}` | Upload JPEG, PNG, or WebP images (10 MB maximum) and read them back |
| `GET /api/state` | Includes the four health collections and the baseline in `prefs` |

Media files are stored under `data/media/` with random names. Removing a health record does not remove its uploaded files; clean up unreferenced media separately if needed. The existing `GET /api/health` remains the server status check.

### Write-request token rule

Set `LAZE_TOKEN` in the backend environment or set `apiToken` in `data/config.json` to enable the legacy UI write-authentication rule. The bot API uses its own required per-bot tokens and scopes regardless of this setting. UI edits to existing versioned records send `If-Match`; a stale edit returns `412` and reloads current data. Bot `PATCH` requests require the ETag returned by the API.
