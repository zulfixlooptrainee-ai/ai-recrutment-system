import json
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from typing import Literal
import requests
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from .database import one, rows, execute, connection
from .evidence import excerpts, pdf_text
from .security import hash_password, verify_password, normalize_email, token, current_user, admin, candidate

app = FastAPI(title='Recruitment Portal API')

class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)

class Registration(Credentials):
    full_name: str = Field(min_length=1, max_length=150)

class Vacancy(BaseModel):
    title: str = Field(min_length=1,max_length=160)
    criteria: list[str] = Field(min_length=1,max_length=20)
    metadata: dict
    deadline: datetime
    hr_email: str
    interview_instructions: str = Field(default='',max_length=3000)

class Review(BaseModel):
    status: str
    notes: str = Field(default='',max_length=4000)


def webhook(path, **kwargs):
    url = os.environ.get('N8N_WEBHOOK_URL','').rstrip('/')
    key = os.environ.get('N8N_WEBHOOK_KEY','')
    if not url or not key or key.startswith('REPLACE_'):
        raise HTTPException(503,'n8n webhook configuration missing.')
    try:
        response = requests.post(url + '/' + path, headers={'X-Recruitment-Key':key}, timeout=(5,120), **kwargs)
        response.raise_for_status()
        return response.json() if response.content else {}
    except (requests.RequestException, ValueError):
        raise HTTPException(502,'n8n did not confirm the operation. Check the workflow and existing records before retrying.')


def upload(file):
    content = file.file.read(1500001)
    if len(content)>1500000 or not content.startswith(b'%PDF-'):
        raise HTTPException(422,'Each document must be a PDF of at most 1.5 MB.')
    result = webhook('recruitment-upload',files={'file':('document.pdf',content,'application/pdf')})
    if isinstance(result,list):
        result = result[0] if result else {}
    if not isinstance(result,dict) or not result.get('file_id'):
        raise HTTPException(502,'Drive upload did not return a file ID.')
    return result['file_id']

@app.get('/', include_in_schema=False)
def portal():
    return RedirectResponse(os.getenv('PORTAL_URL') or 'http://localhost:8501')


@app.get('/health')
def health():
    return {'status':'ok'}

@app.post('/auth/register',status_code=201)
def register(data: Registration):
    user = create_account(data, 'candidate')
    return {'user':user,'access_token':token(user)}


def create_account(data, role):
    email=normalize_email(data.email)
    name=data.full_name.strip()
    if not name or len(data.password)<12:
        raise HTTPException(422,'Name and password of at least 12 characters required.')
    user=one('INSERT INTO recruitment.portal_users(id,email,full_name,password_hash,role) VALUES(%s,%s,%s,%s,%s) ON CONFLICT(email) DO NOTHING RETURNING id,email,full_name,role',(str(uuid4()),email,name,hash_password(data.password),role))
    if not user:
        raise HTTPException(409,'Account already exists.')
    return user


class Assignment(BaseModel):
    email: str = Field(max_length=254)
    action: Literal['promote', 'transfer']
    password: str = Field(min_length=1, max_length=128)


@app.get('/admin/users')
def administrators(user=Depends(admin)):
    return rows("SELECT full_name,email FROM recruitment.portal_users WHERE role='admin' ORDER BY full_name")


@app.post('/admin/users', status_code=201)
def new_admin(data: Registration, user=Depends(admin)):
    return create_account(data, 'admin')


@app.post('/admin/assign')
def assign(data: Assignment, user=Depends(admin)):
    email = normalize_email(data.email)
    if email == user['email']:
        raise HTTPException(422, 'Choose a different account.')
    with connection() as cur:
        cur.execute("""SELECT id,email,role,password_hash FROM recruitment.portal_users
                       WHERE id=%s OR email=%s ORDER BY id FOR UPDATE""", (user['id'], email))
        accounts = cur.fetchall()
        actor = next((x for x in accounts if x['id']==user['id']), None)
        if not actor or actor['role']!='admin' or not verify_password(data.password, actor['password_hash']):
            raise HTTPException(403, 'Check your administrator password and access.')
        target = next((x for x in accounts if x['email']==email), None)
        if not target:
            raise HTTPException(404, 'No account found for that email.')
        if target['role']=='admin' and data.action=='promote':
            raise HTTPException(409, 'This account already has admin access.')
        cur.execute("UPDATE recruitment.portal_users SET role='admin' WHERE id=%s", (target['id'],))
        if data.action=='transfer':
            cur.execute("UPDATE recruitment.portal_users SET role='candidate' WHERE id=%s", (user['id'],))
    return {'email':email, 'action':data.action}


@app.post('/admin/vacancies/{vid}/close')
def close_vacancy(vid: str, user=Depends(admin)):
    # The application trigger shares this row lock. The report worker uses deadline.
    with connection() as cur:
        cur.execute('SELECT id FROM recruitment.vacancies WHERE id=%s FOR UPDATE', (vid,))
        if not cur.fetchone():
            raise HTTPException(404, 'Vacancy not found.')
        cur.execute("""UPDATE recruitment.vacancies
                       SET original_deadline=deadline, deadline=clock_timestamp(), closed_by=%s
                       WHERE id=%s AND deadline>clock_timestamp() RETURNING id,deadline""",
                    (user['id'], vid))
        result = cur.fetchone()
        if not result:
            raise HTTPException(409, 'Vacancy already closed.')
        return result


@app.post('/auth/login')
def login(data: Credentials):
    email=normalize_email(data.email)
    user=one('SELECT * FROM recruitment.portal_users WHERE email=%s',(email,))
    if not user or not verify_password(data.password,user['password_hash']):
        raise HTTPException(401,'Invalid email or password.')
    public={k:user[k] for k in ('id','email','full_name','role')}
    return {'user':public,'access_token':token(public)}

@app.get('/me')
def me(user=Depends(current_user)):
    return user

@app.get('/vacancies')
def vacancies(user=Depends(current_user)):
    if user['role']=='admin':
        return rows('''SELECT v.*, (SELECT count(*) FROM recruitment.applications a WHERE a.vacancy_id=v.id) AS applications, (v.deadline>now()) AS is_open FROM recruitment.vacancies v ORDER BY v.created_at DESC''')
    return rows('''SELECT id,title,criteria,metadata,deadline FROM recruitment.vacancies WHERE deadline>now() ORDER BY created_at DESC''')

@app.post('/admin/vacancies',status_code=201)
def create_vacancy(data: Vacancy,user=Depends(admin)):
    if data.deadline.tzinfo is None or data.deadline<=datetime.now(timezone.utc):
        raise HTTPException(422,'Deadline must be in the future, with a timezone.')
    if not data.title.strip() or any(not x.strip() or len(x)>500 for x in data.criteria):
        raise HTTPException(422,'Provide a title and 1–20 job-related criteria (max 500 characters each).')
    payload=data.model_dump(mode='json')
    payload.update(id=str(uuid4()),hr_email=normalize_email(data.hr_email))
    if not data.interview_instructions.strip():
        payload['interview_instructions']='HR must confirm interview date, time, and venue before sending.'
    webhook('recruitment-vacancy',json=payload)
    result=one('SELECT * FROM recruitment.vacancies WHERE id=%s',(payload['id'],))
    if not result:
        raise HTTPException(502,'Vacancy was not confirmed in the database.')
    return result

@app.post('/candidate/applications',status_code=201)
def apply(vacancy_id: str=Form(...), details: str=Form(...), future_consent: bool=Form(False), processing_consent: bool=Form(False), cv: UploadFile=File(...), portfolio: UploadFile|None=File(None), work: UploadFile|None=File(None), user=Depends(candidate)):
    if not processing_consent:
        raise HTTPException(422,'Document processing consent is required for this prototype.')
    vacancy=one('SELECT id,criteria FROM recruitment.vacancies WHERE id=%s AND deadline>now()',(vacancy_id,))
    if not vacancy:
        raise HTTPException(409,'Vacancy closed or unavailable.')
    existing=one('SELECT id FROM recruitment.applications WHERE vacancy_id=%s AND candidate_id=%s',(vacancy_id,user['id']))
    if existing:
        raise HTTPException(409,'You already applied to this vacancy.')
    try:
        raw=json.loads(details)
    except ValueError:
        raise HTTPException(422,'Invalid application details.')
    if not isinstance(raw,dict):
        raise HTTPException(422,'Invalid application details.')
    keys=('phone','education','experience','skills','expected_salary','availability','portfolio_summary','past_work_summary','portfolio_url','linkedin','github')
    clean={k:str(raw.get(k,'')).strip()[:3000] for k in keys}
    if any(not clean[k] for k in ('phone','experience','skills','expected_salary','availability')):
        raise HTTPException(422,'Complete all required fields.')
    # Validate all file headers and sizes before beginning remote uploads.
    for document in (cv,portfolio,work):
        if document:
            content=document.file.read(1500001)
            document.file.seek(0)
            if len(content)>1500000 or not content.startswith(b'%PDF-'):
                raise HTTPException(422,'Each document must be a PDF of at most 1.5 MB.')
    aid=str(uuid4())
    expiry=(datetime.now(timezone.utc)+timedelta(days=365)).isoformat() if future_consent else None
    payload={'id':aid,'vacancy_id':vacancy_id,'candidate_id':user['id'],'full_name':user['full_name'],'email':user['email'],'details':clean,'cv_file_id':upload(cv),'portfolio_file_id':upload(portfolio) if portfolio else None,'work_file_id':upload(work) if work else None,'talent_consent_until':expiry}
    webhook('recruitment-application',json=payload)
    evidence = {}
    for source, document in [('cv', cv), ('portfolio', portfolio), ('past_work', work)]:
        if document:
            document.file.seek(0)
            evidence[source] = excerpts(pdf_text(document.file.read()), vacancy['criteria'])
    result=one('''UPDATE recruitment.applications SET document_evidence=%s::jsonb
                  WHERE id=%s AND candidate_id=%s RETURNING id,vacancy_id,created_at''',
               (json.dumps(evidence), aid, user['id']))
    if not result:
        raise HTTPException(502,'Application was not confirmed. Check My Applications before retrying.')
    return result

@app.get('/candidate/applications')
def my_applications(user=Depends(candidate)):
    return rows('''SELECT a.id,v.title,v.deadline,v.deadline>now() AS is_open,a.created_at,a.talent_consent_until,COALESCE(h.status,'submitted') AS status FROM recruitment.applications a JOIN recruitment.vacancies v ON v.id=a.vacancy_id LEFT JOIN recruitment.human_reviews h ON h.application_id=a.id WHERE a.candidate_id=%s ORDER BY a.created_at DESC''',(user['id'],))

@app.post('/candidate/applications/{aid}/withdraw-talent-consent')
def withdraw(aid: str,user=Depends(candidate)):
    result=one('UPDATE recruitment.applications SET talent_consent_until=NULL WHERE id=%s AND candidate_id=%s RETURNING id',(aid,user['id']))
    if not result:
        raise HTTPException(404,'Application not found.')
    return {'ok':True}

@app.get('/admin/vacancies/{vid}/applications')
def admin_applications(vid: str,user=Depends(admin)):
    return rows('''SELECT a.*,s.state AS assessment_state,s.evidence_score,s.result,COALESCE(h.status,'under_review') AS review_status,h.notes AS review_notes FROM recruitment.applications a LEFT JOIN recruitment.assessments s ON s.application_id=a.id AND s.vacancy_id=a.vacancy_id AND s.kind='current' LEFT JOIN recruitment.human_reviews h ON h.application_id=a.id WHERE a.vacancy_id=%s ORDER BY a.created_at DESC''',(vid,))

@app.get('/admin/vacancies/{vid}/shortlist')
def shortlist(vid: str,user=Depends(admin)):
    return rows('''SELECT p.*,a.cv_file_id,a.portfolio_file_id,a.work_file_id,a.email FROM recruitment.provisional_shortlist p JOIN recruitment.applications a ON a.id=p.application_id WHERE p.vacancy_id=%s ORDER BY p.kind,p.position''',(vid,))

@app.get('/admin/vacancies/{vid}/reports')
def reports(vid: str,user=Depends(admin)):
    return rows('''SELECT r.id,r.kind,r.state,r.gmail_message_id,r.claimed_at,(SELECT count(*) FROM recruitment.drafts d WHERE d.report_id=r.id) AS total_drafts,(SELECT count(*) FROM recruitment.drafts d WHERE d.report_id=r.id AND d.state='created') AS created_drafts FROM recruitment.reports r WHERE r.vacancy_id=%s ORDER BY r.kind''',(vid,))

@app.post('/admin/applications/{aid}/retry-assessment', status_code=202)
def retry_assessment(aid: str, user=Depends(admin)):
    # Only restart failed current applications. Leave HR decisions and report snapshots intact.
    job = one("""UPDATE recruitment.assessments s
                 SET state='pending', attempts=0, lease_until=NULL, result=NULL, evidence_score=NULL
                 FROM recruitment.applications a
                 WHERE a.id=%s AND s.application_id=a.id AND s.vacancy_id=a.vacancy_id
                   AND s.kind='current' AND s.state='review_error'
                 RETURNING s.id,s.state""", (aid,))
    if not job:
        raise HTTPException(409, 'No failed assessment to retry. Refresh applications.')
    return job


@app.post('/admin/applications/{aid}/review')
def review(aid:str,data:Review,user=Depends(admin)):
    if data.status not in ('under_review','shortlisted','not_selected'):
        raise HTTPException(422,'Invalid review status.')
    if not data.notes.strip():
        raise HTTPException(422,'Enter your job-related review reasoning.')
    if not one('SELECT id FROM recruitment.applications WHERE id=%s',(aid,)):
        raise HTTPException(404,'Application not found.')
    execute('''INSERT INTO recruitment.human_reviews(application_id,reviewer_id,status,notes) VALUES(%s,%s,%s,%s) ON CONFLICT(application_id) DO UPDATE SET reviewer_id=EXCLUDED.reviewer_id,status=EXCLUDED.status,notes=EXCLUDED.notes,updated_at=now()''',(aid,user['id'],data.status,data.notes))
    return {'ok':True}
