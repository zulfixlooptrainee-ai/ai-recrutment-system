"""Run with python -m unittest discover -s tests against an empty disposable DB."""
import os
import unittest
from pathlib import Path

import psycopg2
from fastapi import HTTPException
from backend import main as api


@unittest.skipUnless(os.getenv('EMPTY_TEST_DATABASE_URL'), 'Requires an empty test database')
class AdminWorkflow(unittest.TestCase):
    def test_handover_and_close(self):
        from unittest.mock import patch
        with patch.dict(os.environ, DATABASE_URL=os.environ['EMPTY_TEST_DATABASE_URL'],
                        JWT_SECRET='temporary-integration-test-secret-1234'):
            self.assertFalse(api.one("SELECT to_regnamespace('recruitment') AS schema")['schema'])
            for file in ['schema.sql', 'backend/auth_schema.sql']:
                api.execute(Path(file).read_text(encoding='utf8'), None)
            password = 'local-test-only'
            first = api.create_account(api.Registration(email='first@example.org', full_name='First',
                                                       password=password), 'admin')
            second = api.new_admin(api.Registration(email='second@example.org', full_name='Second',
                                                    password=password), first)
            self.assertEqual(second['role'], 'admin')
            applicant = api.register(api.Registration(email='third@example.org', full_name='Third',
                                                       password=password))['user']
            with self.assertRaises(HTTPException):
                api.admin(applicant)
            api.execute("""INSERT INTO recruitment.vacancies(id,title,criteria,deadline,hr_email)
                           VALUES('job','Engineer','["Python"]',now()+interval '1 day','hr@example.org')""")
            insert = """INSERT INTO recruitment.applications
                        (id,vacancy_id,candidate_id,full_name,email,cv_file_id)
                        VALUES(%s,'job',%s,'Test','test@example.org','file')"""
            api.execute(insert, ('a', applicant['id']))
            api.execute(insert, ('b', 'other'))
            self.assertEqual(api.vacancies(first)[0]['applications'], 2)
            api.close_vacancy('job', first)
            self.assertFalse(api.vacancies(applicant))
            self.assertFalse(api.my_applications(applicant)[0]['is_open'])
            with self.assertRaises(HTTPException) as error:
                api.close_vacancy('job', first)
            self.assertEqual(error.exception.status_code, 409)
            with self.assertRaises(psycopg2.errors.RaiseException):
                api.execute(insert, ('c', 'late'))
            claim = 'SELECT report FROM recruitment.claim_report()'
            self.assertEqual(api.one(claim)['report']['kind'], 'past')
            self.assertIsNone(api.one(claim))
            api.execute("""UPDATE recruitment.assessments SET state='review_error', attempts=3
                           WHERE application_id='a'""")
            self.assertEqual(api.retry_assessment('a', first)['state'], 'pending')
            self.assertEqual(api.one("SELECT attempts FROM recruitment.assessments WHERE application_id='a'")['attempts'], 0)
            with self.assertRaises(HTTPException):
                api.retry_assessment('a', first)
            api.execute("""UPDATE recruitment.assessments SET state='done',
                           evidence_score=CASE WHEN application_id='a' THEN 75 ELSE 90 END""")
            self.assertEqual(api.shortlist('job', first)[0]['application_id'], 'b')
            report = api.one(claim)['report']
            self.assertEqual(report['kind'], 'current')
            api.execute("SELECT * FROM recruitment.finish_report(%s,'mock')", (report['report_id'],))
            self.assertEqual(api.reports('job', first)[0]['total_drafts'], 2)
            assignment = api.Assignment(email=applicant['email'], action='promote', password=password)
            api.assign(assignment, first)
            self.assertEqual(len(api.administrators(first)), 3)
            assignment.action = 'transfer'
            assignment.email = second['email']
            api.assign(assignment, first)
            self.assertEqual(len(api.administrators(second)), 2)
            self.assertEqual(api.login(api.Credentials(email=first['email'], password=password))['user']['role'],
                             'candidate')

