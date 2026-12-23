import streamlit as st
from api import request, APIError
import admin
import candidate

st.set_page_config(page_title='HireIntel | Recruitment',page_icon='🎯',layout='wide',initial_sidebar_state='expanded')


def auth():
    left,right=st.columns([1.1,1],gap='large')
    with left:
        st.caption('HIREINTEL  /  AI RECRUITMENT')
        st.title('Recruit once. Build talent for later.')
        st.write('A smarter recruitment workspace for HR teams and candidates.')
        st.divider()
        st.subheader('For hiring teams')
        st.write('Publish vacancies, review job-related documentary evidence, monitor deadline reports and rediscover previous talent.')
        st.subheader('For candidates')
        st.write('Explore opportunities, submit CVs and work samples, and track application status.')
        st.caption('AI-assisted evidence extraction · n8n automation · Human hiring decisions')
    with right:
        with st.container(border=True):
            login,register=st.tabs(['Sign in','Candidate registration'])
            with login:
                st.subheader('Welcome back')
                with st.form('login'):
                    email=st.text_input('Email address'); password=st.text_input('Password',type='password')
                    if st.form_submit_button('Sign in',type='primary',use_container_width=True):
                        result=request('POST','/auth/login',json={'email':email,'password':password})
                        st.session_state.token=result['access_token']; st.session_state.user=result['user']; st.rerun()
                st.caption('HR accounts are created privately by the system administrator.')
            with register:
                st.subheader('Create candidate account')
                with st.form('register'):
                    name=st.text_input('Full name'); email=st.text_input('Email address'); password=st.text_input('Password (12+ characters)',type='password'); confirm=st.text_input('Confirm password',type='password')
                    if st.form_submit_button('Create account',type='primary',use_container_width=True):
                        if password!=confirm:st.error('Passwords do not match.')
                        else:
                            result=request('POST','/auth/register',json={'full_name':name,'email':email,'password':password}); st.session_state.token=result['access_token']; st.session_state.user=result['user']; st.rerun()


def main():
    if not st.session_state.get('token'):
        auth(); return
    user=request('GET','/me'); st.session_state.user=user
    with st.sidebar:
        st.title('HireIntel')
        st.caption('AI Recruitment Workspace')
        st.divider()
        st.write('**'+user['full_name']+'**')
        st.caption('HR / Administrator' if user['role']=='admin' else 'Candidate portal')
        if st.button('Sign out',use_container_width=True):
            st.session_state.clear(); st.rerun()
        st.divider()
        if user['role']=='admin':
            if 'next_admin_nav' in st.session_state:
                st.session_state.admin_nav=st.session_state.pop('next_admin_nav')
            nav=st.radio('Workspace',['Dashboard','Create vacancy','Applications','Shortlist & talent pool','Automation monitor','Admin team'],label_visibility='collapsed',key='admin_nav')
            views={'Dashboard':admin.dashboard,'Create vacancy':admin.create_vacancy,'Applications':admin.applications,'Shortlist & talent pool':admin.shortlist,'Automation monitor':admin.automation,'Admin team':admin.team}
        else:
            if 'next_candidate_nav' in st.session_state:st.session_state.candidate_nav=st.session_state.pop('next_candidate_nav')
            nav=st.radio('Workspace',['Browse vacancies','Apply','My applications'],label_visibility='collapsed',key='candidate_nav')
            views={'Browse vacancies':candidate.show_vacancies,'Apply':candidate.show_apply,'My applications':candidate.show_applications}
        st.divider(); st.caption('Powered by n8n + Groq AI')
        st.caption('Prototype · Human-reviewed hiring')
    views[nav]()

try:
    main()
except APIError as exc:
    st.error(str(exc))
