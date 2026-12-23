# AI Recruitment n8n workflow

## What is included

- AI_Recruitment_Groq_Workflow.json: one importable workflow, six triggers (three authenticated webhooks and three scheduled workers).
- schema.sql: PostgreSQL tables, job queue, database triggers, claim functions and live provisional shortlist view. Run in a NEW project database once.
- See backend/main.py for the request bodies sent by FastAPI.

This is the n8n automation layer, not a complete frontend or FastAPI application. It requires running n8n, a PostgreSQL database and working Google/Groq credentials. No API key is embedded. The workflow starts inactive. Node connection and JS syntax checks passed locally; live n8n, PostgreSQL, Gmail, Drive and Groq execution has not been tested in this environment. Node versions may need alignment with the installed n8n version.

## 1. PostgreSQL

Create a separate database in pgAdmin 4. Execute schema.sql in its Query Tool. Connect every Postgres node to this database via the same least-privilege credential (grant access to the recruitment schema, tables, sequences and functions). Use SSL if remote. Keep all timestamps timezone-aware. Vacancy criteria and deadlines are treated as immutable for this MVP; create a new vacancy ID if requirements change. The database disallows submissions at or after the deadline, including when n8n is offline.

## 2. Google Drive and Gmail

Create a private folder in My Drive, not a public/share-by-link folder. Enable Google Drive API and Gmail API in a Google Cloud project. Configure OAuth consent, add your test user if needed, and create a web OAuth client using the redirect URL displayed by n8n. In n8n create Google Drive OAuth2 and Gmail OAuth2 credentials and authorize the company-controlled Google account. Drive download/upload nodes use Drive credentials; both Gmail HTTP Request nodes use Gmail OAuth2 credentials. Use the HR mailbox for Gmail so drafts are visible to HR. The Gmail scope must allow message sending and draft creation. The Drive scope must permit reading/writing the private files. Replace REPLACE_PRIVATE_FOLDER_ID in Upload to private Google Drive.

Google personal accounts include up to 15 GB shared by Gmail, Drive and Photos; availability depends on remaining quota. Groq has a limited free API plan; higher usage, hosting and managed DB may incur costs. Google OAuth testing credentials may require reauthorization after expiry. Do not use publicly shared candidate documents or a personal mailbox for production HR without authorization.

## 3. AI configuration

Create a Groq API key at https://console.groq.com/keys. In n8n create an HTTP Header Auth credential with header name `Authorization` and value `Bearer YOUR_GROQ_API_KEY` (replace the placeholder with your secret). Select it in the Groq evidence extraction node. The endpoint is already set to https://api.groq.com/openai/v1/chat/completions, and the model in Prepare evidence prompt is already set to `openai/gpt-oss-20b`. No Azure resource or deployment is required. JSON object mode is used; the downstream node validates the evidence array and source quotes. Groq free-plan limits reported in the documentation include 10 requests/minute, 100 requests/day, 8,000 tokens/minute and 200,000 tokens/day for this model; check your account's actual limits. Long CV/portfolio inputs may exceed the token allowance even for one request; the existing worker retries failed jobs and sends persistent errors for human review. The existing workflow is not a quota-aware batching implementation. Text PDFs only in this MVP; scanned/image-only CVs go to manual review after failed attempts. External portfolio links are stored in details but not crawled. PDF portfolios and work samples are analyzed. PDF contents can contain personal information; obtain appropriate authorization for Groq processing and protect access. The model extracts documentary evidence; HR retains final hiring decisions.

## 4. Import and configure webhooks

In n8n create a workflow, choose Import from File, and select AI_Recruitment_Groq_Workflow.json. Create an n8n Header Auth credential: header `X-Recruitment-Key` with a long random secret. Select it for all three webhooks. Keep this secret in FastAPI environment configuration, NEVER in candidate browsers. Configure all credentials, then activate/publish the workflow. Use the production webhook URLs provided by your n8n instance. If self-hosting, use HTTPS and persistent n8n data/encryption keys. Do not give candidates access to n8n itself.

Backend integration (all POST; include X-Recruitment-Key):

| Webhook path                     | Body                                             | Result                 |
| -------------------------------- | ------------------------------------------------ | ---------------------- |
| /webhook/recruitment-upload      | multipart/form-data, one PDF file under `file` | file_id, name          |
| /webhook/recruitment-vacancy     | JSON, see create_vacancy in backend/main.py                    | created vacancy ID     |
| /webhook/recruitment-application | JSON, see apply in backend/main.py                | created application ID |

Upload each CV, portfolio and work PDF separately, then submit returned Drive IDs. CV compulsory; portfolio/past work optional when unavailable. Backend must enforce admin/candidate identity, ownership of file IDs, file scanning, validated application fields, candidate consent, and access control. IDs must be unique strings; retries with the same IDs do not create duplicate rows. Duplicate submissions return no new row; check your DB before retrying. The backend should read PostgreSQL for active vacancies (`deadline > now()`), candidate application status and admin reports. Use `SELECT * FROM recruitment.provisional_shortlist WHERE vacancy_id = ... AND kind = 'current' ORDER BY position;` with a bound parameter for the live review list. Never expose this view directly to candidates.

## 5. Automation behavior

- Vacancy insert: immediately queues a comparison with the latest consented application for each previous candidate. The scheduled worker starts processing on its next tick; past report is sent once all relevant jobs finish. A rediscovery report does not automatically apply candidates to a new vacancy.
- Application insert: queues a new assessment. Every 10 seconds the worker claims one pending item, downloading the CV and any two uploaded supporting PDFs and extracting text. The model proposes criterion-by-criterion evidence, then code checks quotes against supplied text. Evidence coverage = 100 * (supported + 0.5 * partial) / number of approved criteria. Missing evidence is not automatic disqualification. Human HR review is necessary, including applications outside the provisional review set. Equal scores use application ID as stable ordering, not a quality distinction.
- At deadline: report poll runs every 30 seconds. It waits for outstanding assessments (or manual-review errors); the frozen provisional top 10 CVs are attached to a single HR email. Zero candidates yields a text-only report. Deadline delivery can be later than the deadline because of queued assessments, downtime, limits, or API failures. Each individual PDF has a 1.5 MB limit to keep aggregate email attachments within Gmail limits. Existing Drive files supplied outside the upload endpoint must respect that limit as well.
- After the HR report is sent: a draft job is created for each candidate in the review set. Every 20 seconds one draft is saved in Gmail. Only HR can proofread, approve and send. Date, time and venue come from vacancy interview_instructions; if not specified, HR must supply them. This does not book calendar events or send invitations to candidates.

## 6. Error handling and operational limits

- Assessment attempts are leased for 15 minutes and retried up to three times. Errors eventually become `review_error` and require HR attention. Monitor queue backlogs and failed executions in n8n and database. Current applications have priority over rediscovery jobs. One job per tick is a simple MVP, not a guarantee of throughput.
- Email/draft claims are intentionally NOT retried automatically after an ambiguous failure (to avoid sending duplicates). Check Gmail Sent/Drafts for the report reference or recipient/subject and reconcile the database: if the email exists, call `SELECT * FROM recruitment.finish_report(report_id, 'gmail_message_id');` with actual values; if confirmed not sent, reset the specific reports row to pending. For a draft that exists, set state to created and record its Gmail draft ID; if confirmed absent, reset the specific drafts row to pending. Never reset blindly. Report IDs are in the subject. A worker execution stopping after the external operation but before the database update requires this manual recovery.
- Consent expiry excludes previous candidates from new matching and past reports. This is not a full privacy retention system. Implement deletion/retention of DB rows and private Drive files, consent withdrawal, access auditing, candidate correction, and appropriate privacy controls in the backend before handling real applicants. Historic reports and email attachments require separate retention handling. Restrict access to n8n; workflow execution payload saving is disabled, but application/infrastructure logs and manual runs may still expose personal data.
- Test with synthetic CVs before production. Configure the model, email and DB first. Create a vacancy with a short deadline, upload a text PDF, submit a sample application with consent if applicable, wait for the assessment and report, check the draft, then create a second vacancy and verify rediscovery. Also test zero applicants, late submission, duplicate ID, invalid PDF, expired consent, API failure and no matching evidence.

## References

- https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.postgres/
- https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.googledrive/file-operations/
- https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.extractfromfile/
- https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/create
- https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send
- https://console.groq.com/docs/api-reference
- https://console.groq.com/docs/rate-limits
- https://console.groq.com/docs/model/openai/gpt-oss-20b
- https://support.google.com/drive/answer/9312312
