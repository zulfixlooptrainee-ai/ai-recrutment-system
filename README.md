# HireIntel

HireIntel is a recruitment portal for candidates and HR teams. Candidates apply for vacancies and track their applications. HR teams define evaluation criteria, review supporting evidence from PDFs, and record hiring decisions.

**HR makes the final decision.** The workflow scores how much of the requested evidence appears in submitted documents. A low score can mean a document lacks detail. It does not establish a candidate's ability.

## How the project works

```mermaid
flowchart LR
    Users[Candidates and HR] --> UI[Streamlit]
    UI --> API[FastAPI]
    API --> DB[(PostgreSQL)]
    API -->|Authenticated webhooks| N[n8n]
    N <--> DB
    N <--> D[Private Google Drive]
    N -->|Document text| G[Groq]
    N --> M[Gmail reports and drafts]
```

1. **HR publishes a vacancy** with 1–20 criteria and a future deadline in Pakistan time. The workflow also checks previous applications with active talent-matching consent. A match does not submit a new application.
2. **A candidate applies** with contact details, experience, skills, a CV and optional portfolio or work samples. Processing consent is required. Candidates can withdraw optional future matching consent later.
3. **FastAPI validates the submission** and forwards each PDF to n8n for private Drive storage. PostgreSQL queues the assessment when the application is saved.
4. **A scheduled worker extracts evidence** using Groq and checks quotes against the source text. Coverage is calculated as `100 × (supported criteria + 0.5 × partially supported criteria) / total criteria`.
5. **HR reviews applications** in the dashboard, including those outside the provisional top 10. Candidates can see their own review status.
6. **After the deadline**, n8n waits for assessment processing, emails the report to HR and creates Gmail invitation drafts for the provisional list. Portal review decisions are stored separately and do not control these drafts. HR must check recipients, dates, venue and wording before sending. No calendar events are booked.

## Project files

| Path | Purpose |
| --- | --- |
| [frontend/](frontend/) | Streamlit entry point, candidate and admin screens, API client |
| [backend/main.py](backend/main.py) | FastAPI routes, PDF checks and n8n requests |
| [backend/security.py](backend/security.py) | Password hashing, JWT authentication and role checks |
| [backend/database.py](backend/database.py) | PostgreSQL connections |
| [backend/create_admin.py](backend/create_admin.py) | Private admin account creation |
| [schema.sql](schema.sql) | Recruitment tables, assessment queue, triggers and shortlist view |
| [backend/auth_schema.sql](backend/auth_schema.sql) | Portal accounts and human reviews |
| [AI_Recruitment_Groq_Workflow.json](AI_Recruitment_Groq_Workflow.json) | Importable n8n workflow with three webhooks and three scheduled workers |
| [N8N_SETUP.md](N8N_SETUP.md) | Provider credentials, webhook configuration and worker behavior |

## Run locally on Windows

Use PowerShell from the project root. You need Python 3.10 or later, PostgreSQL, and a running n8n instance. The full workflow also requires Google Drive and Gmail OAuth credentials and a Groq API key.

### 1. Install the Python dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

The commands below use the virtual environment directly. Keep your existing `.env` if you already configured it.

### 2. Initialize PostgreSQL

Create a new database such as `hireintel` in pgAdmin. Open its Query Tool and execute [schema.sql](schema.sql) first, then [backend/auth_schema.sql](backend/auth_schema.sql). If the recruitment schema is already installed, run only the missing auth schema. Keep existing recruitment data intact.

Configure FastAPI and every n8n PostgreSQL node to use this same database. If n8n runs in Docker, use a database hostname reachable from the container.

### 3. Configure the environment

Edit the root `.env` using [.env.example](.env.example) as a template.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string such as `postgresql://user:password@localhost:5432/hireintel` |
| `N8N_WEBHOOK_URL` | Production webhook base such as `http://localhost:5678/webhook`. FastAPI appends each endpoint name. |
| `N8N_WEBHOOK_KEY` | Shared secret matching the n8n header `X-Recruitment-Key` |
| `JWT_SECRET` | Independent random secret of at least 32 characters |
| `API_URL` | FastAPI base URL, normally `http://127.0.0.1:8000` |

Run this command twice and use a different output for each secret.

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

Keep secrets out of version control. Configure Google and Groq credentials in n8n.

### 4. Connect the automation

Import [AI_Recruitment_Groq_Workflow.json](AI_Recruitment_Groq_Workflow.json) into n8n. Follow the [n8n setup guide](N8N_SETUP.md) to assign PostgreSQL, Drive, Gmail and Groq credentials. Replace `REPLACE_PRIVATE_FOLDER_ID` with the private Drive folder ID. Assign the same header credential to all three webhooks and publish the workflow.

### 5. Create an admin and start both services

In the first terminal, create the initial admin once using a password of 12–128 characters. Then start FastAPI.

```powershell
.\.venv\Scripts\python.exe -m backend.create_admin
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

In a second terminal at the project root, start Streamlit.

```powershell
.\.venv\Scripts\python.exe -m streamlit run frontend/main.py
```

Open the [portal](http://localhost:8501) or explore the [interactive API documentation](http://127.0.0.1:8000/docs). Candidates register in the portal.

## Verify the setup

Use synthetic applicant data and a test mailbox you control. The workflow **automatically emails HR reports** and saves candidate invitations as drafts.

1. Open [GET /health](http://127.0.0.1:8000/health). Expect `{"status":"ok"}`. This checks only that FastAPI responds.
2. Sign in as admin and create a test vacancy with a future deadline. Confirm it appears in the candidate portal.
3. Register a candidate and apply with a text-based CV. Each PDF must be at most 1,500,000 bytes. Check that the application appears in both portals.
4. Inspect the assessment in the HR dashboard after the worker runs. Save a review decision and confirm the updated status in the candidate account.
5. After the deadline and processing finish, check the HR inbox and Gmail Drafts. Confirm the recipients and attachments without sending invitations.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Portal cannot reach FastAPI | Check `API_URL`, the backend terminal and the health endpoint. |
| Vacancy creation or upload fails | Check workflow activation, the production `/webhook` base, header secret and n8n execution history. |
| Assessments stay pending | Check the scheduled worker, shared database, Drive access and Groq quota. Scanned PDFs may need manual review. External links are stored without crawling. |
| HR cannot open a CV | Sign in with the authorized Google account and check private folder permissions. |
| Report arrives late | Check pending assessments, worker errors and Gmail credentials. |
| Refresh signs you out | Sign in again. Streamlit keeps login state in the current session. |

## Limits and data handling

This is a local MVP. Use a new vacancy if criteria or deadlines change. Failed uploads can leave private files in Drive, so check for orphaned files before retrying. Withdrawing future matching consent does not erase prior reports or emails.

Before processing real applicant data, review authorization for external processing, retention and deletion, HTTPS, access auditing and account recovery. The portal lacks email verification, password reset, rate limiting, malware scanning and multi-company isolation. PDF header and size checks cannot detect malicious content.
