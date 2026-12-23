from datetime import datetime, timedelta, timezone
import streamlit as st
from api import request

PKT=timezone(timedelta(hours=5))


def dashboard():
    st.title('Recruitment command center')
    st.caption('Manage vacancies, review candidate evidence and monitor n8n automation.')
    jobs=request('GET','/vacancies')
    a,b,c,d=st.columns(4)
    a.metric('Vacancies',len(jobs)); b.metric('Open',sum(j['is_open'] for j in jobs)); c.metric('Closed',sum(not j['is_open'] for j in jobs)); d.metric('Applications',sum(j['applications'] for j in jobs))
    st.subheader('Vacancy overview')
    if jobs:
        st.dataframe([{'Vacancy':j['title'],'Department':j['metadata'].get('department',''),'Status':'Open' if j['is_open'] else 'Closed','Applications':j['applications'],'Deadline (UTC)':j['deadline']} for j in jobs],hide_index=True,use_container_width=True)
    else:
        st.info('No vacancies yet. Create your first vacancy from the sidebar.')
    st.caption('Metrics reflect PostgreSQL records. Scheduled n8n workers update the underlying data.')


def create_vacancy():
    st.title('Create a vacancy')
    st.caption('Publishing a vacancy also queues a search of previous consented candidate records.')
    with st.form('create_vacancy'):
        a,b=st.columns(2)
        title=a.text_input('Job title *'); department=b.text_input('Department')
        description=st.text_area('Job description *')
        a,b=st.columns(2)
        location=a.text_input('Location / Remote'); employment_type=b.selectbox('Employment type',['Full-time','Part-time','Contract','Internship'])
        salary=st.text_input('Salary range',placeholder='PKR 80,000–120,000')
        st.subheader('Approved assessment criteria')
        criteria_text=st.text_area('One job-relevant criterion per line (1–20) *',placeholder='Experience developing REST APIs with FastAPI\nExperience with PostgreSQL')
        st.caption('Use job-related, measurable skills and experience only. Criteria and deadlines are immutable in the current n8n workflow.')
        a,b=st.columns(2)
        date=a.date_input('Application deadline date (PKT)',value=datetime.now(PKT).date()+timedelta(days=7),min_value=datetime.now(PKT).date())
        clock=b.time_input('Deadline time (PKT)',value=datetime.strptime('17:00','%H:%M').time())
        hr_email=st.text_input('HR report email *',value=st.session_state.user['email'])
        instructions=st.text_area('Interview instructions for email drafts',placeholder='HR confirms date, time, and venue before sending.')
        submitted=st.form_submit_button('Publish vacancy',type='primary',use_container_width=True)
    if submitted:
        criteria=[c.strip() for c in criteria_text.splitlines() if c.strip()]
        deadline=datetime.combine(date,clock,tzinfo=PKT)
        if not title.strip() or not description.strip() or not 1<=len(criteria)<=20 or deadline<=datetime.now(PKT):
            st.error('Enter a title, description, 1–20 criteria and a future deadline.'); return
        payload={'title':title,'criteria':criteria,'metadata':{'department':department,'description':description,'location':location,'employment_type':employment_type,'salary_range':salary},'deadline':deadline.isoformat(),'hr_email':hr_email,'interview_instructions':instructions}
        with st.spinner('Publishing and queuing talent rediscovery...'):
            job=request('POST','/admin/vacancies',json=payload)
        st.success('Vacancy published. Talent rediscovery queued.')
        st.caption('Reference: '+job['id'])


def select_job(key):
    jobs=request('GET','/vacancies')
    if not jobs:
        st.info('No vacancies available.'); return None
    lookup={j['id']:j for j in jobs}
    vid=st.selectbox('Select vacancy',list(lookup),format_func=lambda x:lookup[x]['title']+' · '+('Open' if lookup[x]['is_open'] else 'Closed'),key=key)
    return lookup[vid]


def documents(item):
    for name,key in [('CV','cv_file_id'),('Portfolio','portfolio_file_id'),('Previous work','work_file_id')]:
        value=item.get(key)
        if value and all(c.isalnum() or c in '-_' for c in value):
            st.link_button('Open '+name+' in private Google Drive','https://drive.google.com/file/d/'+value+'/view')
    st.caption('Access requires an authorized Google account. Files are not publicly shared.')


def evidence(item):
    result=item.get('result') or {}
    if item.get('evidence_score') is not None:
        st.write('Documentary evidence coverage: **'+str(item['evidence_score'])+'%**')
    st.caption('Coverage reflects documented claims, not independently verified competency or suitability.')
    if result.get('evidence'):
        st.dataframe(result['evidence'],hide_index=True,use_container_width=True)
    elif result.get('error'):
        st.warning(result['error'])
    else:
        st.info('No completed evidence report yet.')


def applications():
    st.title('Candidate applications')
    job=select_job('app_job')
    if not job:return
    apps=request('GET','/admin/vacancies/'+job['id']+'/applications')
    st.caption('All applicants are available for human review, including candidates outside the provisional shortlist.')
    a,b,c=st.columns(3); a.metric('Received',len(apps)); b.metric('Analyzed',sum(x['assessment_state']=='done' for x in apps)); c.metric('Manual review errors',sum(x['assessment_state']=='review_error' for x in apps))
    search=st.text_input('Search by name or email').lower().strip()
    visible=[x for x in apps if search in (x['full_name']+' '+x['email']).lower()]
    if not visible: st.info('No applications match.')
    for item in visible:
        with st.expander(item['full_name']+' | '+(item.get('assessment_state') or 'pending')+' | '+item['review_status'].replace('_',' ').title()):
            st.write(item['email']); st.write('**Application details**'); st.json(item['details'],expanded=False)
            documents(item); evidence(item)
            with st.form('review_'+item['id']):
                statuses=['under_review','shortlisted','not_selected']
                status=st.selectbox('Human review decision',statuses,index=statuses.index(item['review_status']),format_func=lambda x:x.replace('_',' ').title())
                notes=st.text_area('Job-related review reasoning',value=item.get('review_notes') or '')
                if st.form_submit_button('Save HR decision'):
                    request('POST','/admin/applications/'+item['id']+'/review',json={'status':status,'notes':notes}); st.success('Human decision saved.'); st.rerun()


def shortlist():
    st.title('Provisional shortlist & talent rediscovery')
    job=select_job('shortlist_job')
    if not job:return
    records=request('GET','/admin/vacancies/'+job['id']+'/shortlist')
    st.info('AI coverage is documentary evidence only. HR makes final decisions and should review all applicants; earlier applicants must confirm renewed interest and availability.')
    current,past=st.tabs(['Current applications','Previous talent pool'])
    for tab,kind in ((current,'current'),(past,'past')):
        with tab:
            group=[r for r in records if r['kind']==kind]
            if not group:st.caption('No completed matching records yet.')
            for row in group:
                with st.expander(str(row['position'])+'. '+row['full_name']+' — Evidence coverage '+str(row['evidence_score'])+'%'):
                    st.write(row['email']); documents(row); evidence(row)
    st.caption('The provisional list refreshes as n8n completes assessments. It does not automatically change candidate status.')


def automation():
    st.title('Automation monitor')
    job=select_job('automation_job')
    if not job:return
    reports=request('GET','/admin/vacancies/'+job['id']+'/reports')
    st.caption('The deadline worker waits for queued assessments. Gmail candidate invitations remain drafts until HR sends them.')
    for row in reports:
        with st.container(border=True):
            st.subheader('Deadline report' if row['kind']=='current' else 'Talent rediscovery report')
            a,b,c=st.columns(3); a.metric('Report status',row['state'].title()); b.metric('Draft jobs',row['total_drafts']); c.metric('Drafts created',row['created_drafts'])
            if row.get('gmail_message_id'): st.caption('Gmail message reference: '+row['gmail_message_id'])
    st.link_button('Open Gmail Drafts','https://mail.google.com/mail/u/0/#drafts')
    st.caption('Open the same HR mailbox authorized in n8n. No interview email is sent from this frontend.')
