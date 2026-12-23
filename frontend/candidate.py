import json
import streamlit as st
from api import request, APIError


def show_vacancies():
    st.title('Find your next opportunity')
    st.caption('Explore open roles and apply using your professional experience and work samples.')
    jobs=request('GET','/vacancies')
    query=st.text_input('Search vacancies',placeholder='Python, developer, sales...').lower().strip()
    filtered=[j for j in jobs if not query or query in (j['title']+' '+str(j['metadata'])+' '+str(j['criteria'])).lower()]
    st.caption(f'{len(filtered)} open opportunities')
    for job in filtered:
        m=job['metadata']
        with st.container(border=True):
            st.subheader(job['title'])
            st.caption(' · '.join(str(m.get(k,'')) for k in ('department','location','employment_type') if m.get(k)))
            st.write(m.get('description',''))
            st.write('**Salary range:**',m.get('salary_range') or 'Not disclosed')
            st.write('**Application deadline (UTC):**',job['deadline'])
            with st.expander('Job requirements'):
                for c in job['criteria']:
                    st.write('• '+c)
            if st.button('Apply now',key='apply_'+job['id'],type='primary'):
                st.session_state.selected_job=job['id']
                st.session_state.next_candidate_nav='Apply'
                st.rerun()
    if not filtered:
        st.info('No matching active vacancies.')


def show_apply():
    st.title('Submit an application')
    jobs=request('GET','/vacancies')
    if not jobs:
        st.info('There are no active vacancies.')
        return
    options={j['id']:j for j in jobs}
    ids=list(options)
    selected=st.session_state.get('selected_job')
    vid=st.selectbox('Vacancy',ids,index=ids.index(selected) if selected in ids else 0,format_func=lambda i:options[i]['title'],key='application_vacancy')
    st.caption('Your account name and email will be used for this application.')
    st.write('**Requirements:**')
    for item in options[vid]['criteria']:
        st.write('• '+item)
    with st.form('application_form',clear_on_submit=False):
        st.subheader('Personal & professional information')
        a,b=st.columns(2)
        phone=a.text_input('Phone number *')
        salary=b.text_input('Expected salary *',placeholder='PKR 100,000 / month')
        education=st.text_area('Education / qualifications')
        experience=st.text_area('Relevant experience *',placeholder='Years of experience, roles and responsibilities')
        skills=st.text_area('Job-related skills *')
        availability=st.text_input('Availability / notice period *')
        st.subheader('Work evidence')
        cv=st.file_uploader('CV / Resume (PDF) *',type=['pdf'],key='cv')
        portfolio=st.file_uploader('Portfolio (PDF, if available)',type=['pdf'],key='portfolio')
        work=st.file_uploader('Previous work sample (PDF, if available)',type=['pdf'],key='work')
        st.caption('Each document must be at most 1.5 MB. Use text-based PDFs; scanned documents may require manual review.')
        portfolio_summary=st.text_area('Portfolio summary')
        past_work_summary=st.text_area('Previous work summary')
        portfolio_url=st.text_input('Portfolio URL')
        a,b=st.columns(2)
        github=a.text_input('GitHub URL')
        linkedin=b.text_input('LinkedIn URL')
        st.caption('External URLs are saved for HR review; the n8n workflow does not crawl them.')
        st.subheader('Data preferences')
        consent=st.checkbox('I agree that my application documents will be stored privately in Google Drive and analyzed using Groq AI for this application. *')
        future=st.checkbox('Allow my application to be considered for relevant future vacancies for up to 12 months (optional).')
        submitted=st.form_submit_button('Submit application',type='primary',use_container_width=True)
    if submitted:
        if not cv or not consent or not all(x.strip() for x in (phone,experience,skills,salary,availability)):
            st.error('Complete required fields, upload your CV and confirm document processing.')
            return
        files={}
        for key,doc in [('cv',cv),('portfolio',portfolio),('work',work)]:
            if doc is not None:
                if doc.size>1500000 or not doc.getvalue().startswith(b'%PDF-'):
                    st.error('Invalid PDF or document exceeds 1.5 MB.')
                    return
                files[key]=(doc.name,doc.getvalue(),'application/pdf')
        details=dict(phone=phone,expected_salary=salary,education=education,experience=experience,skills=skills,availability=availability,portfolio_summary=portfolio_summary,past_work_summary=past_work_summary,portfolio_url=portfolio_url,github=github,linkedin=linkedin)
        with st.spinner('Uploading documents and submitting your application...'):
            result=request('POST','/candidate/applications',data={'vacancy_id':vid,'details':json.dumps(details),'future_consent':str(future).lower(),'processing_consent':'true'},files=files)
        st.success('Application submitted successfully. Your application is now queued for review.')
        st.caption('Application reference: '+result['id'])


def show_applications():
    st.title('My applications')
    apps=request('GET','/candidate/applications')
    a,b,c=st.columns(3)
    a.metric('Applications',len(apps)); b.metric('Shortlisted',sum(x['status']=='shortlisted' for x in apps)); c.metric('In review / submitted',sum(x['status'] in ('submitted','under_review') for x in apps))
    if not apps:
        st.info('You have not submitted an application yet.')
    for item in apps:
        with st.container(border=True):
            st.subheader(item['title'])
            if not item['is_open']:
                st.caption('Applications closed - Your submission remains on file.')
            st.write('Status: **'+item['status'].replace('_',' ').title()+'**')
            st.caption('Submitted: '+str(item['created_at']))
            if item.get('talent_consent_until'):
                st.caption('Future opportunity permission until '+str(item['talent_consent_until']))
                if st.button('Withdraw future matching permission',key='withdraw_'+item['id']):
                    request('POST','/candidate/applications/'+item['id']+'/withdraw-talent-consent')
                    st.rerun()
