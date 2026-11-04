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
Install dependencies (if you haven't already):

bash
npm install
npm install lucide-react xlsx
Start the development server:

bash
npm run dev
Open your browser and go to:
http://localhost:3000/results/test-123

(Note: test-123 is a dummy Job ID used for testing. In production, this ID will be passed by the Search Form).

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