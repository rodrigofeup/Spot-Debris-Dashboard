# SpotDebris Dashboard

The SpotDebris! dashboard for the analysis of .fits telescope images and respective space debris validation by domain experts.

## Demo Video



https://github.com/user-attachments/assets/7e554099-1b72-48f2-b5cc-d7b7ca2f9762



## Architecture

- `backend/`: FastAPI service with upload endpoint validation for `.fits` files
- `frontend/`: React + Vite client with three routes:
	- Home (`/`) - This is where the operator uploads the image files and initiates the pipelines and catalog processing.
	- Dashboard Main (`/dashboard/main`) - This is the main view (Currently only one). Processed images will be displayed here, as will the main interactive features for streak validation and potential debris confirmation.
	- Dashboard History (`/dashboard/history`) - This is where the operator can track the history logs of detections and export a report.
- `docker-compose.yml`: orchestrates frontend + backend

## Current Scope

- Upload flow validates `.fits` in frontend and backend.
- Successful upload redirects from Home to Dashboard Main.
- Backend now creates a `run_id` and executes a prototype pipeline in background:
	- FITS parsing and WCS extraction (Astropy)
	- Gaia DR3 cone-search attempt (Astroquery)
	- ASTRiDE integration point with safe fallback when package is unavailable

## Run With Docker (Windows Docker Desktop)

From the repository root:

```bash
copy .env.example .env
docker compose up --build
```

Host ports can be changed within the `.env` file if they are blocked in user computer:

```env
BACKEND_PORT=8000
FRONTEND_PORT=5600
SPOTDEBRIS_GAIA_ROW_LIMIT=5000
SPOTDEBRIS_GAIA_GMAG_LIMIT=18.5
SPOTDEBRIS_GAIA_OVERLAY_LIMIT=1000
```

Gaia query behavior in this prototype:

- cone radius is derived from FITS FOV diagonal
- row limit is explicit and reproducible (`SPOTDEBRIS_GAIA_ROW_LIMIT`)
- star count is filtered by Gaia G magnitude (`SPOTDEBRIS_GAIA_GMAG_LIMIT`)
- rendered star overlays are capped for UI performance (`SPOTDEBRIS_GAIA_OVERLAY_LIMIT`)

Example alternative for restricted environments:

```env
BACKEND_PORT=18000
FRONTEND_PORT=15600
```

Services:

- Frontend: http://localhost:${FRONTEND_PORT}
- Backend API docs: http://localhost:${BACKEND_PORT}/docs

## API Endpoint (prototype)

- `POST /api/v1/uploads/fits`
	- multipart key: `file`
	- accepts only filenames ending in `.fits`
	- creates `run_id` and queues background processing

- `GET /api/v1/runs`
	- list all runs for history dashboard

- `GET /api/v1/runs/{run_id}`
	- get run status and metadata

- `GET /api/v1/runs/{run_id}/result`
	- get pipeline output payload for one run

## Local Development Without Docker

Backend:

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```
