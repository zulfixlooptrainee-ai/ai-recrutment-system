import re
from datetime import datetime, timedelta, timezone
import streamlit as st
from api import request

PKT=timezone(timedelta(hours=5))


def navigate(page, key, vid):
    st.session_state.next_admin_nav = page
    st.session_state[key] = vid
    st.rerun()


def local_time(value):
    return datetime.fromisoformat(value).astimezone(PKT).strftime('%d %b %Y, %I:%M %p PKT')


def dashboard():
    st.markdown("""<style>
    [data-testid="stMetric"] {background:white;border:1px solid #dce6ee;
      padding:14px 18px;border-radius:14px;border-top:3px solid #0c8078}
    [data-testid="stVerticalBlockBorderWrapper"] {background:white}
    </style>""", unsafe_allow_html=True)
    heading, refresh = st.columns([5,1])
    heading.title('Hiring overview')
    refresh.button('Refresh', use_container_width=True)
    if 'notice' in st.session_state:
        st.success(st.session_state.pop('notice'))
    jobs=request('GET','/vacancies')
    opened=sum(j['is_open'] for j in jobs)
    for col, label, value in zip(st.columns(4), ['Vacancies','Open','Closed','Applications'],
                                 [len(jobs),opened,len(jobs)-opened,sum(j['applications'] for j in jobs)]):
        col.metric(label,value)
    if not jobs:
        st.info('Create your first vacancy from the sidebar.')
        return
    left,right=st.columns([3,2])
    query=left.text_input('Find a vacancy',placeholder='Search by title or department').strip().lower()
    state=right.radio('Status',['All','Open','Closed'],horizontal=True)
    visible=[j for j in jobs if query in (j['title']+' '+str(j['metadata'].get('department',''))).lower()
             and (state=='All' or j['is_open']==(state=='Open'))]
    if not visible:
        st.info('No vacancies match these filters.')
        return
    lookup={j['id']:j for j in visible}
    vid=st.selectbox('Vacancy',list(lookup),format_func=lambda k:
        f"{lookup[k]['title']}  |  {lookup[k]['applications']} applications  |  {k[:8]}")
    job=lookup[vid]
    with st.container(border=True):
        title,count=st.columns([3,1])
        title.subheader(job['title'])
        title.markdown((':green[Open]  /  Closes ' if job['is_open'] else ':gray[Closed]  /  ')+local_time(job['deadline']))
        count.metric('Applications',job['applications'])
        if job.get('original_deadline'):
            st.caption('Closed early. Original deadline was '+local_time(job['original_deadline']))
        a,b,c=st.columns(3)
        if a.button('Review applications',type='primary',use_container_width=True):
            navigate('Applications','app_job',vid)
        if b.button('Full shortlist',use_container_width=True):
            navigate('Shortlist & talent pool','shortlist_job',vid)
        if c.button('Report & drafts',use_container_width=True):
            navigate('Automation monitor','automation_job',vid)
        if job['is_open']:
            with st.expander('Close vacancy early'):
                st.warning('This permanently stops new applications. After assessments finish, n8n emails the report to HR and prepares invitation drafts for review.')
                st.text('Report recipient: '+job['hr_email'])
                confirm=st.checkbox('Close this vacancy permanently',key='confirm_'+vid)
                if st.button('Close vacancy',disabled=not confirm,key='close_'+vid):
                    request('POST','/admin/vacancies/'+vid+'/close')
                    st.session_state.notice='Vacancy closed. Track the final report under Report & drafts.'
                    st.rerun()
        else:
            reports=request('GET','/admin/vacancies/'+vid+'/reports')
            for report in reports:
                if report['kind']=='current':
                    st.info(f"HR report {report['state']}  /  {report['created_drafts']} of {report['total_drafts']} drafts ready")
    ranking_table(request('GET','/admin/vacancies/'+vid+'/applications'))
    with st.expander('All vacancy counts'):
        st.dataframe([{'Vacancy':j['title'],'Status':'Open' if j['is_open'] else 'Closed',
                       'Applications':j['applications'],'Deadline':local_time(j['deadline'])} for j in jobs],
                     hide_index=True,use_container_width=True)


def team():
    st.title('Admin team')
    st.caption('Every admin can manage vacancies, view private applications and grant access.')
    if 'notice' in st.session_state:
        st.success(st.session_state.pop('notice'))
    st.dataframe(request('GET','/admin/users'),hide_index=True,use_container_width=True)
    create,assign=st.tabs(['Create admin','Assign or transfer access'])
    with create:
        with st.form('new_admin',clear_on_submit=True):
            name=st.text_input('Full name')
            email=st.text_input('New admin email')
            password=st.text_input('New password (12 to 128 characters)',type='password')
            repeat=st.text_input('Confirm new password',type='password')
            if st.form_submit_button('Create admin',type='primary'):
                if password!=repeat:
                    st.error('Passwords do not match.')
                else:
                    request('POST','/admin/users',json=dict(full_name=name,email=email,password=password))
                    st.session_state.notice='Admin created.'
                    st.rerun()
    with assign:
        action=st.radio('Access change',['promote','transfer'],format_func=lambda x:
            'Add admin and keep my access' if x=='promote' else 'Transfer my admin role')
        email=st.text_input('Existing account email').strip().lower()
        st.caption('Verify the account owner first. A promoted candidate loses candidate portal access.')
        if action=='transfer':
            st.warning('You will be signed out and your account will become a candidate.')
        confirmed=st.checkbox('Grant full admin access to '+email,key=action+':'+email)
        with st.form('assignment',clear_on_submit=True):
            password=st.text_input('Your current password',type='password')
            if st.form_submit_button('Confirm access change',disabled=not (email and confirmed)):
                request('POST','/admin/assign',json=dict(action=action,email=email,password=password))
                if action=='transfer':
                    st.session_state.clear()
                else:
                    st.session_state.notice='Access granted. The new admin should sign in again.'
                st.rerun()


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


SOURCES = {'cv': 'CV', 'portfolio': 'Portfolio', 'past_work': 'Work sample'}


def document_terms(app):
    return {term for doc in app.get('document_evidence', {}).values()
            for term in doc['matches'] if term != 'Experience duration (verify dates)'}


def document_panel(item):
    docs = item.get('document_evidence') or {}
    if not docs:
        st.caption('No local excerpts saved. Review the original PDFs below.')
        return
    st.subheader('Evidence from uploaded documents')
    st.caption('Excerpts from the first pages. Check the original for context, dates and level of proficiency.')
    sources = [key for key in SOURCES if key in docs]
    tabs = st.tabs([SOURCES[key] for key in sources])
    for tab, key in zip(tabs, sources):
        doc = docs[key]
        with tab:
            if not doc['readable']:
                st.info('No readable text. Open the original PDF for manual review.')
                continue
            if doc['matches']:
                st.markdown('**Job criteria and source excerpts**')
                st.dataframe([{'Term or detail':term,'Excerpt':quote} for term,quote in doc['matches'].items()],
                             hide_index=True, use_container_width=True)
            if doc['highlights']:
                st.markdown('**Project and experience excerpts**')
                for quote in doc['highlights']:
                    st.text(quote)
            else:
                st.caption('No additional highlights detected. Check the PDF directly.')


def ranked_applications(apps):
    def score(app):
        value = app.get('evidence_score')
        if app.get('assessment_state') == 'done' and value is not None and 0 <= float(value) <= 100:
            return float(value)
        return None

    ranked = [dict(app, match_pct=score(app)) for app in apps]
    ranked.sort(key=lambda a: (-(a['match_pct'] if a['match_pct'] is not None else -1),
                               a['created_at'], a['id']))
    ranks = {}
    for app in ranked:
        value = app['match_pct']
        app['match_rank'] = ranks.setdefault(value, len(ranks)+1) if value is not None else None
    return ranked


def ranking_table(apps):
    ranked = ranked_applications(apps)
    st.subheader('AI job criteria match')
    if not ranked:
        st.info('No applications yet.')
        return ranked
    scored = sum(app['match_rank'] is not None for app in ranked)
    st.caption(f'{scored} of {len(ranked)} assessed. Each criterion carries equal weight. '
               'Supported earns 1 point, partial earns 0.5 and missing evidence earns 0. '
               'The percentage measures documented coverage. HR verifies suitability.')
    rows = []
    for app in ranked:
        evidence_rows = (app.get('result') or {}).get('evidence', []) if app['match_rank'] else []
        state = app.get('assessment_state') or 'pending'
        rows.append({'Rank':app['match_rank'], 'Candidate':app['full_name'],
                     'AI match':app['match_pct'],
                     'Assessment':'Scored' if app['match_rank'] else
                         {'review_error':'Failed','done':'Score unavailable'}.get(state,state.title()),
                     'Supported':sum(e['status']=='supported' for e in evidence_rows) if evidence_rows else None,
                     'Partial':sum(e['status']=='partial' for e in evidence_rows) if evidence_rows else None,
                     'HR decision':app['review_status'].replace('_',' ').title(),
                     'Email':app['email']})
    st.dataframe(rows, column_config={
        'AI match':st.column_config.ProgressColumn(min_value=0,max_value=100,format='%.0f%%'),
        'Rank':st.column_config.NumberColumn(format='%d')}, hide_index=True,use_container_width=True)
    if scored<len(ranked):
        st.caption('Unscored applications appear last without a rank. Refresh after processing finishes.')
    return ranked


def term_coverage(app, criteria):
    terms = set()
    for criterion in criteria:
        value = re.split(r'[:\t]', criterion, maxsplit=1)[-1]
        for raw in re.split(r'[,;]|\s+(?:and|or)\s+', value, flags=re.I):
            term = raw.strip().lower()
            if term and term not in ('equivalent', 'preferred', 'required') and not re.fullmatch(r'\d+ years?', term):
                terms.add(term)
    if not terms or not any(d['readable'] for d in app.get('document_evidence', {}).values()):
        return None
    return round(100 * len(terms.intersection(t.lower() for t in document_terms(app))) / len(terms))


def compare_documents(apps, job):
    if not apps:
        return
    st.subheader('Document comparison')
    st.caption('Local PDF match counts distinct vacancy terms found in uploaded text. It excludes numeric year requirements. A mention can describe limited experience. This score is independent of AI assessment.')
    for criterion in job.get('criteria', []):
        st.text(criterion)
    counts = {}
    for app in apps:
        if any(doc['readable'] for doc in app.get('document_evidence', {}).values()):
            counts[app['id']] = len(document_terms(app))
    ranks = sorted(set(counts.values()), reverse=True)
    coverage = {app['id']:term_coverage(app,job.get('criteria', [])) for app in apps}
    ordered = sorted(apps, key=lambda a: counts.get(a['id'], -1), reverse=True)
    rows = []
    for app in ordered:
        count = counts.get(app['id'])
        docs = app.get('document_evidence', {})
        rows.append({'Term rank':ranks.index(count)+1 if count is not None else None,
                     'Candidate':app['full_name'], 'Terms':count,
                     'Local PDF match':coverage[app['id']],
                     'PDF mentions':', '.join(sorted(document_terms(app))) or 'None found',
                     'Readable PDFs':', '.join(SOURCES[k] for k in SOURCES if docs.get(k,{}).get('readable')) or 'Manual review',
                     'AI coverage':str(app['evidence_score'])+'%' if app.get('evidence_score') is not None else 'Unavailable'})
    st.dataframe(rows, column_config={'Local PDF match':st.column_config.ProgressColumn(
        min_value=0, max_value=100, format='%.0f%%')}, hide_index=True, use_container_width=True)
    if len(apps)<2:
        return
    lookup = {a['id']:a for a in ordered}
    chosen = st.multiselect('Compare up to three applicants',list(lookup),max_selections=3,
                            format_func=lambda k: lookup[k]['full_name']+' / '+lookup[k]['email'],
                            key='compare_'+job['id'])
    if len(chosen)>=2:
        for col, aid in zip(st.columns(len(chosen)), chosen):
            app = lookup[aid]
            with col:
                st.text(app['full_name'])
                for field in ('experience','skills','education','availability'):
                    st.caption(field.title()+' (application form)')
                    st.text(app['details'].get(field) or 'Not provided')
                for key, label in SOURCES.items():
                    doc = app.get('document_evidence', {}).get(key, {})
                    st.caption(label+' mentions')
                    st.text(', '.join(doc.get('matches', {})) or 'No matches available')
                    for quote in doc.get('highlights', [])[:2]:
                        st.text(quote)


def candidate_profile(item):
    details = item.get('details') or {}
    st.subheader('Application details')
    st.caption('Submitted ' + local_time(item['created_at']))
    left, right = st.columns(2)
    for column, label, value in [
        (left, 'Full name', item['full_name']),
        (right, 'Email', item['email']),
        (left, 'Phone', details.get('phone')),
        (right, 'Expected salary', details.get('expected_salary')),
        (left, 'Availability / notice period', details.get('availability')),
        (right, 'Education', details.get('education')),
    ]:
        column.caption(label)
        column.text(value or 'Not provided')

    for key, label in [('skills', 'Skills'), ('experience', 'Relevant experience'),
                       ('portfolio_summary', 'Portfolio summary'), ('past_work_summary', 'Previous work'),
                       ('portfolio_url', 'Portfolio URL'), ('linkedin', 'LinkedIn'), ('github', 'GitHub')]:
        if details.get(key) or key in ('skills', 'experience'):
            st.markdown('**' + label + '**')
            st.text(details.get(key) or 'Not provided')
    st.divider()
    document_panel(item)
    documents(item)


def applications():
    heading, refresh = st.columns([5,1])
    heading.title('Candidate applications')
    refresh.button('Refresh', key='refresh_apps')
    if 'retry_notice' in st.session_state:
        st.success(st.session_state.pop('retry_notice'))
    job=select_job('app_job')
    if not job:return
    apps=request('GET','/admin/vacancies/'+job['id']+'/applications')
    st.caption('All applicants are available for human review, including candidates outside the provisional shortlist.')
    a,b,c=st.columns(3); a.metric('Received',len(apps)); b.metric('Analyzed',sum(x['assessment_state']=='done' for x in apps)); c.metric('AI assessments failed',sum(x['assessment_state']=='review_error' for x in apps))
    apps = ranking_table(apps)
    compare_documents(apps, job)
    search=st.text_input('Search by name or email').lower().strip()
    visible=[x for x in apps if search in (x['full_name']+' '+x['email']).lower()]
    if not visible: st.info('No applications match.')
    for item in visible:
        failed = item.get('assessment_state') == 'review_error'
        label = 'AI assessment failed' if failed else (item.get('assessment_state') or 'pending').title()
        if item['match_rank'] is not None:
            label = f"Rank {item['match_rank']} | {item['match_pct']:.0f}% AI match"
        with st.expander(item['full_name']+' | '+item['review_status'].replace('_',' ').title()+' | '+label,
                         expanded=len(visible)==1):
            candidate_profile(item)
            if failed:
                st.warning('AI assessment failed. You can still save your HR decision below.')
                st.caption('Retry uses the existing documents and leaves previous reports unchanged.')
                if st.button('Retry AI assessment', key='retry_'+item['id']):
                    request('POST','/admin/applications/'+item['id']+'/retry-assessment')
                    st.session_state.retry_notice='Assessment queued. Refresh after the next n8n assessment run.'
                    st.rerun()
            else:
                evidence(item)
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
