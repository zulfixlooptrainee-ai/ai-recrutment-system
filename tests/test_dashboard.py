import sys
import unittest
from backend.evidence import excerpts
from unittest.mock import patch
from streamlit.testing.v1 import AppTest


def response(method, path, **kwargs):
    if path == '/me':
        return dict(full_name='HR', role='admin')
    if path == '/vacancies':
        return [dict(title='Dev', id='1234', metadata={}, deadline='2027-01-01T12:00:00Z',
                     is_open=True, applications=1, hr_email='hr@example.org')]
    if path.endswith('/applications'):
        return [dict(id='a', full_name='One', email='one@example.org', created_at='2026-12-20T12:00:00Z',
                     assessment_state='review_error', review_status='under_review',
                     details=dict(phone='123456', skills='Python', experience='Three years'),
                     document_evidence={'cv':excerpts('Tools: Git, Python', ['Git, Python']),
                                        'portfolio':excerpts('Built with Python', ['Git, Python'])}),
                dict(id='b', full_name='Two', email='two@example.org', created_at='2026-12-20T12:00:00Z',
                     assessment_state='pending', review_status='under_review', details={})]
    if path.endswith('/shortlist'):
        return [dict(position=1, kind='current', email='one@example.org', full_name='One', evidence_score=80)]
    return []


class Dashboard(unittest.TestCase):
    def test_all_scores(self):
        with patch.object(sys, 'path', ['frontend'] + sys.path):
            from admin import ranked_applications
        apps = [dict(id=str(i), created_at='2026', evidence_score=i, assessment_state='done')
                for i in range(12)]
        apps.append(dict(apps[-1], id='tie'))
        apps.append(dict(apps[0], id='failed', assessment_state='review_error', evidence_score=100))
        ranked = ranked_applications(apps)
        self.assertEqual([x['match_rank'] for x in ranked], [1,1]+list(range(2,13))+[None])
        self.assertEqual(ranked[-2]['match_pct'], 0)
        self.assertIsNone(ranked[-1]['match_pct'])

    def test_dashboard(self):
        with patch.object(sys, 'path', ['frontend'] + sys.path), patch('api.request', response), patch('admin.request', response):
            t = AppTest.from_file('../frontend/main.py', default_timeout=15)
            t.session_state.token = 'test'
            t.run()
            self.assertFalse(t.exception)
            self.assertTrue(t.button(key='close_1234').disabled)
            t.checkbox[0].check().run()
            self.assertFalse(t.button(key='close_1234').disabled)
            t.sidebar.radio[0].set_value('Admin team').run()
            self.assertFalse(t.exception)
            self.assertEqual(t.title[0].value, 'Admin team')
            t.sidebar.radio[0].set_value('Applications').run()
            self.assertFalse(t.exception)
            self.assertFalse(t.json)
            self.assertTrue({'123456', 'Python', 'Three years', 'one@example.org'} <= {x.value for x in t.text})
            self.assertEqual(t.dataframe[1].value.iloc[0]['Terms'], 2)
            self.assertTrue(t.dataframe[1].value['Term rank'].isna().iloc[1])
            t.multiselect[0].set_value(['a','b']).run()
            self.assertFalse(t.exception)
            self.assertIn('Portfolio mentions', [x.value for x in t.caption])

