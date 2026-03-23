# SpotDebris Dashboard

Prototype monorepo for an interactive dashboard focused on `.fits` ingestion and
navigation for the SpotDebris thesis project.

## Architecture

- `backend/`: FastAPI service with upload endpoint validation for `.fits` files
- `frontend/`: React + Vite client with three routes:
	- Home (`/`)
	- Dashboard Main (`/dashboard/main`)
	- Dashboard History (`/dashboard/history`)
- `docker-compose.yml`: orchestrates frontend + backend

## Current Scope

- Upload flow validates `.fits` in frontend and backend.
- Successful upload redirects from Home to Dashboard Main.
- ASTRiDE and Gaia DR3 pipelines are intentionally mocked for this phase.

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
