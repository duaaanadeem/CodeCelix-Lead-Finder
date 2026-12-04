# CodeCelix Lead Finder

WhatsApp-first B2B lead discovery and website inspection platform.

---

## ⚙️ Full-Stack Configuration, Build & Running Locally

### Prerequisites
- **Python:** 3.12+
- **Node.js:** 20+
- **PostgreSQL:** 16+ (running locally on port `5432`)
- **Redis:** 5+ (e.g. local Redis / WSL / Docker / portable `redis-server.exe` on Windows)

---

### 1. Install Dependencies & Build

#### Backend Setup
```bash
cd backend
pip install -e .
```

Copy `backend/.env.example` to `backend/.env` and update values as needed:
- `DATABASE_URL` — PostgreSQL connection string (e.g. `postgresql://postgres:yourpass@localhost:5432/leadfinder`)
- `REDIS_URL` — Redis URL (default: `redis://localhost:6379/0`)
- `AUTH_SECRET` & `REFRESH_SECRET` — random JWT signing secrets
- `DISCOVERY_PROVIDERS` — `auto` (default: uses Google Places when key is set + OpenStreetMap Overpass), or `osm` / `google_places`
- `GOOGLE_PLACES_API_KEY` — optional Google Places API (New) key; if omitted or rate-limited, OpenStreetMap Overpass (`OVERPASS_API_URL`) runs automatically without an API key or billing account
- *(Optional Tier 2 browser inspection + website screenshots)*:
  ```bash
  pip install playwright
  python -m playwright install chromium
  ```

#### Frontend Setup & Build
```bash
cd frontend
npm install
npm run lint
npm run build
```

---

### 2. Database Setup (One-Time)
Create the `leadfinder` database, then run the schema migration, seed file, and GeoNames city loader:
```bash
psql -U postgres -d leadfinder -f backend/db/migrations/001_init_schema.sql
psql -U postgres -d leadfinder -f backend/db/seeds/002_seed.sql
```
Load the GeoNames city catalog into `cities` (from `backend/`):
```bash
cd backend
python -m app.modules.market.geonames_loader --download
```

---

### 3. Run the Full Stack (5 Separate Terminals)

Keep **all 5 terminals running simultaneously** for business discovery, website inspection, lead evaluation, and the dashboard UI to work end-to-end:

#### Terminal 1 — Redis Server (Port `6379`)
```bash
redis-server
```
*(On Windows with portable Redis, run `redis-server.exe` from your Redis folder.)*

#### Terminal 2 — FastAPI Backend API (Port `8000`)
```bash
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-keep-alive 65
```

#### Terminal 3 — Orchestrator Worker
Handles business discovery, queues candidate inspections, evaluates accepted/rejected leads, and finalizes jobs:
```bash
cd backend
python -m arq app.workers.orchestrator_worker.WorkerSettings
```

#### Terminal 4 — Website Inspector Worker
Crawls discovered business websites for published WhatsApp links/numbers and chatbot vendor signals:
```bash
cd backend
python -m arq app.workers.inspector_worker.WorkerSettings
```

#### Terminal 5 — Frontend Web App (Port `3000`)
Development mode (hot reload):
```bash
cd frontend
npm run dev
```
Or production build & start:
```bash
cd frontend
npm run build
npm run start
```
Open [http://localhost:3000](http://localhost:3000) in your browser.

### Optional: Run Full Stack with Docker Compose
If you have Docker Desktop / Docker Engine installed and prefer containers over the 5 local terminals:
```bash
docker compose -f backend/docker/docker-compose.yml up --build
```
In another terminal, load the GeoNames city catalog once PostgreSQL is healthy:
```bash
docker compose -f backend/docker/docker-compose.yml exec api python -m app.modules.market.geonames_loader --download
```

---

### 4. Verification, Tests & Build Commands

- **Backend unit & module tests:**
  ```bash
  cd backend
  python -m pytest tests/ -q
  ```
- **Frontend lint & production build:**
  ```bash
  cd frontend
  npm run lint
  npm run build
  ```

---

# CodeCelix Lead Finder - Results Dashboard

This module is the frontend Results Dashboard for the CodeCelix Lead Finder. It displays the discovered leads, allows users to filter and sort the data, view evidence of WhatsApp/chatbot detection, provide feedback, and export the data to CSV or XLSX.

## 📌 Features Implemented

- **Summary Statistics:** Displays job progress, total candidates, inspected sites, and accepted leads.
- **Search & Filtering:** 
  - Text search by business name.
  - Filter by WhatsApp Type (Manual/Automated).
  - Filter by Chatbot status (Yes/No).
- **Lead Table:** 
  - Sortable columns.
  - Clean UI with visual badges for statuses (Confirmed, Manual, Chatbot Yes/No).
  - Client-side pagination.
- **Evidence Drawer:** Clicking "View" on a lead slides out a panel showing:
  - Website URL and WhatsApp number.
  - Chatbot detection status.
  - Website screenshot placeholder.
  - Source URL for WhatsApp evidence.
- **Lead Feedback:** Feedback buttons (Correct, Wrong WhatsApp, Wrong Chatbot, Not Relevant) inside the drawer.
- **Export:** CSV and XLSX export functionality. It attempts to hit the backend export endpoint first, and falls back to client-side generation if the backend is not ready.

## 🛠️ Tech Stack

- **Framework:** Next.js (App Router, TypeScript)
- **Styling:** Tailwind CSS
- **Icons:** Lucide React (`lucide-react`)
- **Export Library:** SheetJS (`xlsx`)

## 🚀 How to Run Locally

1. Navigate to the frontend folder:
   ```bash
   cd frontend
   ```
2. Install dependencies (if you haven't already):
   ```bash
   npm install
   npm install lucide-react xlsx
   ```
3. Start the development server:
   ```bash
   npm run dev
   ```
4. Open your browser and go to:
   http://localhost:3000/results/test-123

   *(Note: test-123 is a dummy Job ID used for testing. In production, this ID will be passed by the Search Form).*

🔗 API Integration (For Backend Team)
Currently, the dashboard uses mock data when the API is unreachable. When the backend endpoints are ready, the dashboard expects the following contracts (aligned with the project spec):

GET /api/v1/search-jobs/{id} -> To fetch job status, shortfall, and stats.

GET /api/v1/search-jobs/{id}/leads -> To fetch the list of leads. (Supports filter params like ?hot=true&wa_type=MANUAL).

GET /api/v1/search-jobs/{id}/export?format=csv|xlsx -> To download the leads.

POST /api/v1/leads/{id}/feedback -> To submit feedback ({ "type": "CORRECT" | "WRONG_WHATSAPP" | "WRONG_CHATBOT" | "NOT_RELEVANT" }).

📁 File Structure
app/results/[jobId]/page.tsx - The main dashboard page, handles data fetching, filtering, and pagination.

components/LeadTable.tsx - The sortable table component.

components/EvidenceDrawer.tsx - The right-side sliding panel showing lead details.

components/FeedbackButtons.tsx - The feedback submission buttons.

components/ExportButtons.tsx - Handles CSV/XLSX downloads.

types/lead.ts - TypeScript interfaces for the Lead and SearchJob objects.

⚠️ Important Note for Search Module
To preview this dashboard easily during development, the root page (app/page.tsx) is currently redirecting to /results/test-123.
When the Search Form is ready, please remove the redirect from app/page.tsx and replace it with your search form component.