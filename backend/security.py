import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from .database import one

bearer = HTTPBearer(auto_error=False)


def secret():
    value = os.environ.get('JWT_SECRET', '')
    if len(value) < 32 or value.startswith('REPLACE_'):
        raise RuntimeError('Configure JWT_SECRET with a random secret of at least 32 characters.')
    return value


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600000).hex()
    return salt + ':' + digest


def verify_password(password, stored):
    salt, digest = stored.split(':', 1)
    actual = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600000).hex()
    return hmac.compare_digest(actual, digest)


def normalize_email(value):
    email = value.strip().lower()
    parts = email.split('@')
    if len(parts) != 2 or not parts[0] or '.' not in parts[1] or any(c.isspace() for c in email) or any(c in email for c in '<>') or len(email) > 254:
        raise HTTPException(422, 'Enter a valid email address.')
    return email


def token(user):
    now = datetime.now(timezone.utc)
    return jwt.encode({'sub': user['id'], 'role': user['role'], 'iat': now, 'exp': now + timedelta(hours=4)}, secret(), algorithm='HS256')


def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    if not credentials:
        raise HTTPException(401, 'Please log in.')
    try:
        payload = jwt.decode(credentials.credentials, secret(), algorithms=['HS256'], options={'require': ['sub','exp']})
    except jwt.InvalidTokenError:
        raise HTTPException(401, 'Session expired. Please log in again.')
    user = one('SELECT id,email,full_name,role FROM recruitment.portal_users WHERE id=%s', (payload['sub'],))
    if not user or user['role'] != payload.get('role'):
        raise HTTPException(401, 'Account unavailable.')
    return user


def admin(user=Depends(current_user)):
    if user['role'] != 'admin':
        raise HTTPException(403, 'Admin access required.')
    return user


def candidate(user=Depends(current_user)):
    if user['role'] != 'candidate':
        raise HTTPException(403, 'Candidate access required.')
    return user
