# AMS Estimation Web — Option 2

Standalone web app with central database storage.
Completely independent of `ams-estimation-api/` (Option 1 / ICA MCP).

## What this is
- A **hosted version** of the AMS estimation HTML app served from FastAPI
- All estimates are saved to a **SQLite database** (`ams_estimates.db`)
- Users can save, list, reload and compare past estimates via a **History tab**
- Runs on port **8001** (so it can coexist with Option 1 on port 8000)

## Folder structure
```
ams-estimation-web/
  server.py          — FastAPI: serves app.html + save/list/get API
  app.html           — Full estimation app with Save button + History tab
  requirements.txt   — fastapi, uvicorn, sqlalchemy, pydantic
  ams_estimates.db   — SQLite DB (auto-created on first run, git-ignored)
```

## Run
```powershell
cd ams-estimation-web
python -m pip install -r requirements.txt
python -m uvicorn server:app --host 0.0.0.0 --port 8001 --reload
```

Then open: http://localhost:8001/app

## API endpoints
| Method | URL | Description |
|--------|-----|-------------|
| GET    | /app | Serve the HTML estimation app |
| GET    | /health | Health check |
| POST   | /api/estimates | Save an estimate (inputs + results + metadata) |
| GET    | /api/estimates | List saved estimates (newest first) |
| GET    | /api/estimates/{id} | Get full detail of one estimate |
| DELETE | /api/estimates/{id} | Delete an estimate |

## Publishing as ICA Skill App
1. Deploy this server to any cloud (Railway, Render, IBM Code Engine)
2. In watsonx Orchestrate → **Apps** → Add → paste the public `/app` URL
3. The agent can now surface the HTML form as an embedded skill panel
