import os
import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
BASE_URL = os.getenv('API_URL','http://127.0.0.1:8000').rstrip('/')

class APIError(Exception):
    pass


def request(method,path,**kwargs):
    headers={}
    if st.session_state.get('token'):
        headers['Authorization']='Bearer '+st.session_state.token
    try:
        response=requests.request(method,BASE_URL+path,headers=headers,timeout=(5,420),**kwargs)
    except requests.RequestException:
        raise APIError('Backend connection failed. Check that FastAPI is running.')
    try:
        result=response.json()
    except ValueError:
        result={}
    if response.status_code>=400:
        if response.status_code==401 and st.session_state.get('token'):
            st.session_state.pop('token',None)
            st.session_state.pop('user',None)
            st.rerun()
        detail=result.get('detail','Request failed.') if isinstance(result,dict) else 'Request failed.'
        if isinstance(detail,list):
            detail='; '.join(str(x.get('msg','Invalid field')) for x in detail if isinstance(x,dict))
        raise APIError(str(detail))
    return result
