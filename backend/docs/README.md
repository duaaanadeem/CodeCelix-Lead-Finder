# Backend Documentation & Contracts

Maintained by Integration & QA: OpenAPI spec export, endpoint contracts, and verification commands.

## OpenAPI Specification (`openapi.json`)

The canonical REST API contract is exported directly from `app.main:app` into [`backend/docs/openapi.json`](./openapi.json).

### Regenerate after API route or schema changes
```bash
cd backend
python scripts/export_openapi.py
```

### Verify no schema drift (used in CI & contract tests)
```bash
cd backend
python scripts/export_openapi.py --check
```

## API Route Groups
- **Health & Evidence:** `GET /health`, `GET /v1/evidence/{file_name}`
- **Authentication & Sessions (`/v1/auth/*`):** register, login, current user (`me`), refresh, logout, logout-all, forgot-password, reset-password, change-password
- **Markets (`/v1/markets/*`):** supported countries/niches, city catalog lookup, lead time/yield estimation
- **Search Jobs (`/v1/search-jobs/*`):** create, list, status detail, SSE live events, cancel, resume, delete, live worker activity monitor
- **Results & Feedback (`/v1/search-jobs/{job_id}/leads`, `/export`, `/v1/leads/{lead_id}/feedback`):** filtered lead table, CSV/XLSX export, verification feedback
- **Admin (`/v1/admin/*`):** user quota management, rate/inspector limits, vendor chatbot signatures
