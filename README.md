# SpotDebris Dashboard

The SpotDebris! dashboard for the analysis of .fits telescope images and respective space debris validation by domain experts.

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
- ASTRiDE and Gaia DR3 pipelines are intentionally mocked for this phase (Not yet implemented).

## Run With Docker (Windows Docker Desktop)

From the repository root:

```bash
docker compose up --build
```

Services:

- Frontend: http://localhost:5173
- Backend API docs: http://localhost:8000/docs

## API Endpoint (prototype)

- `POST /api/v1/uploads/fits`
	- multipart key: `file`
	- accepts only filenames ending in `.fits`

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
