# Laze/Raze

Laze/Raze is a Korean-language planner with daily, weekly, monthly, and component-gallery views. The frontend uses React 19, Vite, TypeScript, and Astryx Core. FastAPI stores the full planner state in `data/planner.json`; the file is created from the Korean sample data on first API import.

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

Vite proxies `/api` to `http://127.0.0.1:8789`, matching the operator-managed local server. The existing vanilla listener remains untouched until the operator replaces it. To use a separate local backend during development, change the Vite proxy target to an available port and start `uvicorn backend.main:app` from the repository root on that same port.

## Data and dates

`backend/main.py` exposes the planner REST API and serves `frontend/dist` with an SPA fallback. All generated timestamps and the current-time indicator use Asia/Seoul (KST). Diary API payloads use `{ "content": "..." }` and persist as the compatible `diaries[date].text` field. Weekly notes use the same content mapping.

The planner JSON is local application data and is excluded from Git. `/api/reset` restores the Korean sample centered on November 30, 2026.

Planner state uses `schemaVersion: 3`. Todo classification uses reusable `tags` with `tagIds` and `primaryTagId`; the one-time migration converts the former categories to tags. Routines remain separate and have no tags.

## Health records API

The backend migrates schema version 2 to 3 after first writing `data/backups/planner-pre-health-YYYYMMDD-HHMMSS.json`. The migration adds empty `meals`, `workouts`, and `inbody` arrays, an empty `healthWeeks` map, and `prefs.kcalBaseline` (default `2200`, allowed range `1000`–`5000`). It does not import external health data. Routines remain separate.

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

Set `LAZE_TOKEN` in the backend environment or set `apiToken` in `data/config.json` to enable write authentication. With a token configured, every `POST`, `PUT`, `PATCH`, or `DELETE` request that supplies `X-Laze-Token` must match it or receives `401`. Requests without that header are allowed from loopback and private/link-local LAN addresses so the local browser UI continues to work; other clients must send the matching token. Reads remain open. With no token configured, requests work as before.
