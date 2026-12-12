# CRM – Central Account Management

A custom CRM application built independently using **React, FastAPI, SQLAlchemy and SQLite/PostgreSQL**. Designed to manage properties, agents, bookings, revenue, tasks and regional business operations through role-based access.

## Features

### 1. Authentication and Role-Based Access
- Email/password authentication with JWT.
- Three user roles:
  - `admin`
  - `regional_manager`
  - `agent`
- Role-based data visibility and permissions.

| Role | Access and Permissions |
|---|---|
| Admin | Full access to CRM data and editing across the system. |
| Regional Manager | Access to regional data and permission to manage Agent information. |
| Agent | Read-only access to assigned information. |

### 2. Property and Business Management
- Manage properties and property owners.
- Maintain guest and booking information.
- Track booking status, revenue and estimated owner payouts.
- Manage tasks and follow-ups.
- Validate booking date overlaps and guest capacity.
- View dashboard information and business performance.

### 3. Google Sheets Integration

Supports two-way synchronization between Google Sheets and the CRM.

- Import Google Sheets data into the CRM.
- Export CRM changes to Google Sheets.
- Edit records directly in Google Sheets.
- Edit records inside the CRM using Edit Mode.
- Keep corresponding records updated across both systems.

**Google Sheets data structure:**
1. `Properties`
2. `Agents`
3. `Bookings`
4. `Tasks`

Stable record IDs are used to associate related records across sheets.

### 4. AI-Powered Business Reports

Integrated with the **Groq API using GPT-OSS 120B** to generate AI-powered business report summaries.

Report use cases include:
- Revenue summaries.
- Regional performance analysis.
- Agent performance summaries.
- Booking insights.
- Business performance summaries.

AI reports use CRM business data to provide readable summaries and insights.

### 5. Dashboard and Analytics
- Revenue and booking overview.
- Property and agent information.
- Regional business visibility.
- Estimated owner payout information.
- AI-generated business summaries.

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React |
| Backend | Python, FastAPI |
| Database | SQLAlchemy, SQLite / PostgreSQL |
| Authentication | JWT |
| AI Reports | Groq API – GPT-OSS 120B |
| External Data Integration | Google Sheets API |
| Frontend Development Server | Vite |
| Deployment | Render |

## Run Locally

### Backend

```bash
cd backend
python -m venv venv
```

Windows:

```powershell
venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create the `.env` file using `.env.example` as a reference, then configure the required environment variables.

Start the backend:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Backend: http://127.0.0.1:8001

API Documentation: http://127.0.0.1:8001/docs

### Frontend

Open a separate terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend: http://localhost:5173

Set the frontend API URL in `frontend/.env`:

```env
VITE_API_URL=http://127.0.0.1:8001
```

Restart Vite after changing environment variables.

## Environment Configuration

Configure these values in the backend `.env` file or hosting environment:

```env
DATABASE_URL=sqlite:///./crm.db
JWT_SECRET=your-long-random-secret
ACCESS_TOKEN_MINUTES=720

BOOTSTRAP_ADMIN_EMAIL=admin@example.com
BOOTSTRAP_ADMIN_PASSWORD=change-this-password

GOOGLE_SERVICE_ACCOUNT_JSON=credentials/google-service-account.json
GOOGLE_SHEET_ID=your-google-spreadsheet-id

GROQ_API_KEY=your-groq-api-key
GROQ_MODEL=openai/gpt-oss-120b
```

Use the exact environment variable names expected by the application configuration.

**Security:** Never commit API keys, service-account JSON files, passwords or other secrets to GitHub.

## Google Sheets Setup

1. Enable the Google Sheets API in Google Cloud.
2. Create a Google service account.
3. Generate a service-account JSON key.
4. Share the target spreadsheet with the service-account email as an Editor.
5. Configure the spreadsheet ID and service-account credentials in the backend environment.
6. Verify the connection and test both import and export operations.

Keep guest and owner information private. Do not make sensitive spreadsheets publicly editable.

## AI Report Configuration

Configure the Groq API key securely on the backend.

Selected model:

```env
GROQ_MODEL=openai/gpt-oss-120b
```

The AI integration is intended for business summaries and CRM analytics.

## Deployment

The application can be deployed using separate frontend and backend services on Render.

Recommended deployment configuration:

- Backend: Render Web Service.
- Frontend: Render Static Site or Web Service.
- Database: Managed PostgreSQL.
- Frontend API URL: Deployed backend URL.
- Configure CORS to allow the deployed frontend origin.
- Store all API credentials and service-account secrets in hosting environment variables.

## Production Readiness

Before using the application with real customer information, maintain:
- Regular database backups.
- Secure API-key and credential management.
- Backend-enforced role permissions.
- Audit logging for important changes.
- Rate limiting and authentication protection.
- Password reset and account administration.
- Database migrations using Alembic.
- Automated API and integration tests.
- Google Sheets sync error handling and conflict management.
- Deployment and backup restoration verification.

---

**Project:** Central Account Management CRM  
**Architecture:** React + FastAPI + SQLAlchemy  
**AI Model:** GPT-OSS 120B via Groq  
**Data Integration:** Google Sheets Two-Way Sync

**Live link :-** https://central-account-management-crm-1.onrender.com/
