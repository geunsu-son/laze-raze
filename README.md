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

Planner state uses `schemaVersion: 2`. Todo classification uses reusable `tags` with `tagIds` and `primaryTagId`; the one-time migration converts the former categories to tags. Routines remain separate and have no tags. Health collections are reserved for a later schema version.
