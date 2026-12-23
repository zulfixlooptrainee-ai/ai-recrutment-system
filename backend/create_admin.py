from getpass import getpass
from uuid import uuid4
from .database import execute, one
from .security import hash_password, normalize_email

if __name__ == '__main__':
    name = input('Admin name: ').strip()
    email = normalize_email(input('Admin email: '))
    password = getpass('Password (at least 12 characters): ')
    if not name or len(password) < 12 or len(password) > 128:
        raise SystemExit('Invalid name or password length.')
    if one('SELECT id FROM recruitment.portal_users WHERE email=%s', (email,)):
        raise SystemExit('Email already exists. No account was changed.')
    execute('INSERT INTO recruitment.portal_users(id,email,full_name,password_hash,role) VALUES(%s,%s,%s,%s,%s)', (str(uuid4()),email,name,hash_password(password),'admin'))
    print('Admin created.')
