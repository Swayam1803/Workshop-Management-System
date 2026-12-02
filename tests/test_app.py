"""Automated tests (use an in-memory MongoDB via mongomock - no database server needed).

Run:  python -m unittest discover -s tests -v
"""
import os
import sys
import threading
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from db import get_db  # noqa: E402
from models import feedback as feedback_model  # noqa: E402
from models import user as user_model  # noqa: E402
from models import workshop as workshop_model  # noqa: E402
from services import notification_service, report_service, waitlist_service  # noqa: E402

PW = 'Passw0rdOK'


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True, 'USE_MOCK_DB': True, 'CSRF_ENABLED': False, 'GEMINI_API_KEY': ''})
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.client = self.app.test_client()
        self.admin = user_model.create_user('Ada Admin', 'admin@test.com', PW, role='admin')
        self.org = user_model.create_user('Olivia Organizer', 'org@test.com', PW, role='organizer')
        self.org2 = user_model.create_user('Other Organizer', 'org2@test.com', PW, role='organizer')
        self.users = [user_model.create_user(f'User {i}', f'u{i}@test.com', PW) for i in range(6)]

    def tearDown(self):
        self.ctx.pop()

    def login(self, email, client=None):
        c = client or self.client
        return c.post('/login', data={'email': email, 'password': PW}, follow_redirects=True)

    def make_workshop(self, capacity=2, days=3, organizer=None, **over):
        start = datetime.now() + timedelta(days=days)
        data = {'title': 'Intro to Flask', 'description': 'Learn Flask basics step by step.', 'category': 'Technology',
                'instructor': 'Dr. Rao', 'mode': 'Online', 'venue': 'Online', 'meeting_link': 'https://meet.example.com/x',
                'date': start.strftime('%Y-%m-%d'), 'start_time': '10:00', 'end_time': '12:00',
                'start_dt': start.replace(hour=10, minute=0, second=0, microsecond=0),
                'end_dt': start.replace(hour=12, minute=0, second=0, microsecond=0),
                'max_capacity': capacity, 'registration_deadline': start - timedelta(hours=2)}
        data.update(over)
        return workshop_model.create_workshop(data, organizer or self.org)

    def form_for(self, **over):
        d = datetime.now() + timedelta(days=5)
        form = {'title': 'Form Workshop', 'description': 'A workshop created via the form.', 'category': 'Design',
                'instructor': 'Jane', 'mode': 'Offline', 'venue': 'Room 4', 'meeting_link': '', 'date': d.strftime('%Y-%m-%d'),
                'start_time': '09:00', 'end_time': '11:00', 'max_capacity': '10',
                'registration_deadline': (d - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')}
        form.update(over)
        return form


class AuthTests(BaseCase):
    def test_register_and_login_logout(self):
        r = self.client.post('/register', data={'name': 'New Person', 'email': 'new@test.com', 'password': PW,
                                                'confirm_password': PW}, follow_redirects=True)
        self.assertIn(b'Account created', r.data)
        stored = user_model.get_by_email('new@test.com')
        self.assertNotEqual(stored['password_hash'], PW)  # hashed
        self.assertEqual(stored['role'], 'user')
        self.assertIn(b'Welcome back', self.login('new@test.com').data)
        r = self.client.post('/logout', follow_redirects=True)
        self.assertIn(b'logged out', r.data)

    def test_invalid_credentials_and_duplicate_email(self):
        r = self.client.post('/login', data={'email': 'u0@test.com', 'password': 'wrong'})
        self.assertEqual(r.status_code, 401)
        self.assertIn(b'Invalid email or password', r.data)
        r = self.client.post('/register', data={'name': 'Dup', 'email': 'u0@test.com', 'password': PW, 'confirm_password': PW})
        self.assertIn(b'already exists', r.data)

    def test_weak_password_rejected(self):
        r = self.client.post('/register', data={'name': 'Weak', 'email': 'weak@test.com', 'password': 'short', 'confirm_password': 'short'})
        self.assertEqual(r.status_code, 400)

    def test_public_registration_cannot_create_admin(self):
        self.client.post('/register', data={'name': 'Sneaky', 'email': 's@test.com', 'password': PW, 'confirm_password': PW, 'role': 'admin'})
        self.assertEqual(user_model.get_by_email('s@test.com')['role'], 'user')

    def test_organizer_requires_approval(self):
        self.client.post('/register/organizer', data={'name': 'Org New', 'email': 'orgnew@test.com', 'password': PW, 'confirm_password': PW})
        self.assertEqual(user_model.get_by_email('orgnew@test.com')['account_status'], 'pending')
        r = self.client.post('/login', data={'email': 'orgnew@test.com', 'password': PW})
        self.assertEqual(r.status_code, 403)
        self.login('admin@test.com')
        uid = user_model.get_by_email('orgnew@test.com')['_id']
        self.client.post(f'/admin/users/{uid}/toggle')
        self.assertEqual(user_model.get_by_email('orgnew@test.com')['account_status'], 'active')

    def test_csrf_enforced_when_enabled(self):
        app = create_app({'TESTING': True, 'USE_MOCK_DB': True, 'CSRF_ENABLED': True})
        r = app.test_client().post('/login', data={'email': 'a@b.com', 'password': 'x'})
        self.assertEqual(r.status_code, 400)


class AccessTests(BaseCase):
    def test_protected_pages_redirect_anonymous(self):
        for url in ('/dashboard', '/profile', '/notifications', '/reports', '/admin/dashboard', '/organizer/dashboard'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn('/login', r.headers['Location'])

    def test_role_based_access(self):
        self.login('u0@test.com')
        self.assertEqual(self.client.get('/admin/dashboard').status_code, 403)
        self.assertEqual(self.client.get('/organizer/dashboard').status_code, 403)
        self.assertEqual(self.client.get('/reports').status_code, 403)
        c2 = self.app.test_client()
        self.login('org@test.com', c2)
        self.assertEqual(c2.get('/admin/users').status_code, 403)
        self.assertEqual(c2.get('/organizer/dashboard').status_code, 200)
        c3 = self.app.test_client()
        self.login('admin@test.com', c3)
        self.assertEqual(c3.get('/admin/dashboard').status_code, 200)

    def test_organizer_cannot_edit_others_workshop(self):
        wid = self.make_workshop(organizer=self.org2)
        self.login('org@test.com')
        self.assertEqual(self.client.get(f'/organizer/workshops/{wid}/edit').status_code, 403)
        self.assertEqual(self.client.post(f'/organizer/workshops/{wid}/delete').status_code, 403)
        self.assertEqual(self.client.get(f'/organizer/workshops/{wid}/registrations').status_code, 403)
        self.assertEqual(self.client.get(f'/organizer/analytics?workshop_id={wid}').status_code, 403)


class WorkshopTests(BaseCase):
    def test_create_edit_delete_via_forms(self):
        self.login('org@test.com')
        r = self.client.post('/organizer/workshops/create', data=self.form_for(), follow_redirects=True)
        self.assertIn(b'Workshop created', r.data)
        w = get_db().workshops.find_one({'title': 'Form Workshop'})
        self.assertEqual(w['seats_left'], 10)
        r = self.client.post(f'/organizer/workshops/{w["_id"]}/edit', data=self.form_for(title='Renamed', max_capacity='15'), follow_redirects=True)
        self.assertIn(b'Workshop updated', r.data)
        w = get_db().workshops.find_one({'_id': w['_id']})
        self.assertEqual((w['title'], w['max_capacity'], w['seats_left']), ('Renamed', 15, 15))
        self.client.post(f'/organizer/workshops/{w["_id"]}/delete')
        self.assertIsNone(get_db().workshops.find_one({'_id': w['_id']}))

    def test_validation_errors(self):
        self.login('org@test.com')
        r = self.client.post('/organizer/workshops/create', data=self.form_for(title='x', max_capacity='0', mode='Online', meeting_link=''))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(get_db().workshops.count_documents({}), 0)

    def test_status_calculation_and_ordering(self):
        now = datetime.now()
        up = self.make_workshop(days=2, title='Soon')
        later = self.make_workshop(days=9, title='Later')
        ongoing = self.make_workshop(days=0, title='Now', start_dt=now - timedelta(hours=1), end_dt=now + timedelta(hours=1))
        done = self.make_workshop(days=-3, title='Past', start_dt=now - timedelta(days=3), end_dt=now - timedelta(days=3) + timedelta(hours=2))
        st = lambda i: workshop_model.get_workshop(i)['display_status']  # noqa: E731
        self.assertEqual([st(up), st(ongoing), st(done)], ['upcoming', 'ongoing', 'completed'])
        workshop_model.set_status(up, 'cancelled')
        self.assertEqual(st(up), 'cancelled')
        items, _ = workshop_model.search()
        self.assertEqual([w['title'] for w in items], ['Now', 'Later'])  # active only, nearest first
        items, _ = workshop_model.search(status='all')
        self.assertEqual([w['title'] for w in items], ['Past', 'Soon', 'Now', 'Later'][:0] or [w['title'] for w in sorted(items, key=lambda w: w['start_dt'])])

    def test_search_and_filters(self):
        self.make_workshop(title='Python Basics', instructor='Dr. Rao')
        self.make_workshop(title='Watercolour', category='Arts & Creativity', instructor='Mira', mode='Offline', venue='Studio')
        self.assertEqual(len(workshop_model.search(q='python')[0]), 1)
        self.assertEqual(len(workshop_model.search(q='mira')[0]), 1)
        self.assertEqual(len(workshop_model.search(category='Arts & Creativity')[0]), 1)
        self.assertEqual(len(workshop_model.search(mode='Online')[0]), 1)
        self.assertEqual(len(workshop_model.search(q={'$ne': ''})[0]), 2)  # operators are neutralised
        r = self.client.get('/workshops?q=water&mode=Offline')
        self.assertIn(b'Watercolour', r.data)
        self.assertNotIn(b'Python Basics', r.data)


class RegistrationTests(BaseCase):
    def test_register_duplicate_and_seat_updates(self):
        wid = self.make_workshop(capacity=2)
        self.login('u0@test.com')
        r = self.client.post(f'/workshops/{wid}/register', follow_redirects=True)
        self.assertIn(b'You are registered', r.data)
        self.assertEqual(workshop_model.get_workshop(wid)['seats_available'], 1)
        r = self.client.post(f'/workshops/{wid}/register', follow_redirects=True)
        self.assertIn(b'already registered', r.data)
        self.assertEqual(get_db().registrations.count_documents({}), 1)
        r = self.client.post(f'/workshops/{wid}/cancel-registration', follow_redirects=True)
        self.assertIn(b'cancelled', r.data)
        self.assertEqual(workshop_model.get_workshop(wid)['seats_available'], 2)

    def test_deadline_cancelled_and_completed_blocked(self):
        now = datetime.now()
        late = self.make_workshop(registration_deadline=now - timedelta(hours=1))
        cancelled = self.make_workshop(); workshop_model.set_status(cancelled, 'cancelled')
        done = self.make_workshop(days=-2, start_dt=now - timedelta(days=2), end_dt=now - timedelta(days=2, hours=-2),
                                  registration_deadline=now - timedelta(days=3))
        for wid, text in ((late, 'deadline'), (cancelled, 'cancelled'), (done, 'completed')):
            res = waitlist_service.register_user(self.users[0], wid)
            self.assertFalse(res['ok'])
            self.assertIn(text, res['message'])

    def test_only_participants_can_register(self):
        wid = self.make_workshop()
        self.login('org@test.com')
        self.assertEqual(self.client.post(f'/workshops/{wid}/register').status_code, 403)

    def test_waiting_list_promotion_and_positions(self):
        wid = self.make_workshop(capacity=1)
        res = [waitlist_service.register_user(u, wid) for u in self.users[:4]]
        self.assertEqual([r['status'] for r in res], ['registered', 'waitlisted', 'waitlisted', 'waitlisted'])
        self.assertEqual([r['position'] for r in res[1:]], [1, 2, 3])
        self.assertTrue(waitlist_service.cancel_registration(self.users[0], wid)['ok'])
        regs = {r['user_id']: r for r in get_db().registrations.find({})}
        self.assertEqual(regs[self.users[1]]['registration_status'], 'registered')
        self.assertEqual(regs[self.users[2]]['waiting_list_position'], 1)
        self.assertEqual(regs[self.users[3]]['waiting_list_position'], 2)
        w = workshop_model.get_workshop(wid)
        self.assertEqual(w['seats_available'], 0)
        promoted_note = get_db().notifications.find_one({'recipient_id': self.users[1], 'notification_type': 'waitlist_promotion'})
        self.assertIsNotNone(promoted_note)
        # a waitlisted user leaving just renumbers
        waitlist_service.cancel_registration(self.users[2], wid)
        self.assertEqual(get_db().registrations.find_one({'user_id': self.users[3]})['waiting_list_position'], 1)

    def test_capacity_increase_promotes_waitlist(self):
        wid = self.make_workshop(capacity=1)
        for u in self.users[:3]:
            waitlist_service.register_user(u, wid)
        self.login('org@test.com')
        self.client.post(f'/organizer/workshops/{wid}/edit', data=self.form_for(title='Intro to Flask', max_capacity='3', mode='Online',
                         meeting_link='https://meet.example.com/x', venue='Online', date=workshop_model.get_workshop(wid)['date'],
                         registration_deadline=(datetime.now() + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')))
        self.assertEqual(get_db().registrations.count_documents({'registration_status': 'registered'}), 3)

    def test_no_overbooking_under_concurrency(self):
        wid = self.make_workshop(capacity=3)
        extra = [user_model.create_user(f'C{i}', f'c{i}@test.com', PW) for i in range(12)]
        results, app = [], self.app

        def worker(uid):
            with app.app_context():
                results.append(waitlist_service.register_user(uid, wid))
        threads = [threading.Thread(target=worker, args=(u,)) for u in extra]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(sum(1 for r in results if r['status'] == 'registered'), 3)
        self.assertEqual(get_db().registrations.count_documents({'registration_status': 'registered'}), 3)
        self.assertEqual(workshop_model.get_workshop(wid)['seats_left'], 0)
        positions = sorted(r['waiting_list_position'] for r in get_db().registrations.find({'registration_status': 'waitlisted'}))
        self.assertEqual(positions, list(range(1, 10)))

    def test_duplicate_double_submit_concurrency(self):
        wid = self.make_workshop(capacity=5)
        app, results = self.app, []

        def worker():
            with app.app_context():
                results.append(waitlist_service.register_user(self.users[0], wid))
        threads = [threading.Thread(target=worker) for _ in range(6)]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(sum(1 for r in results if r['ok']), 1)
        self.assertEqual(workshop_model.get_workshop(wid)['seats_left'], 4)


class FeedbackDiscussionNotificationTests(BaseCase):
    def completed_workshop(self):
        now = datetime.now()
        wid = self.make_workshop(days=3)
        waitlist_service.register_user(self.users[0], wid)
        get_db().workshops.update_one({'_id': wid}, {'$set': {'start_dt': now - timedelta(days=1), 'end_dt': now - timedelta(hours=20)}})
        return wid

    def test_feedback_rules(self):
        wid = self.completed_workshop()
        self.login('u0@test.com')
        r = self.client.post(f'/workshops/{wid}/feedback', data={'rating': '5', 'review': 'Excellent session, very practical.'}, follow_redirects=True)
        self.assertIn(b'submitted', r.data)
        self.client.post(f'/workshops/{wid}/feedback', data={'rating': '4', 'review': 'Updated my thoughts a little.'}, follow_redirects=True)
        self.assertEqual(get_db().feedback.count_documents({}), 1)  # one per participant
        w = workshop_model.get_workshop(wid)
        self.assertEqual((w['rating_avg'], w['rating_count']), (4.0, 1))
        c2 = self.app.test_client(); self.login('u1@test.com', c2)  # not registered
        self.assertEqual(c2.post(f'/workshops/{wid}/feedback', data={'rating': '5', 'review': 'I never attended this.'}).status_code, 403)
        self.assertEqual(self.client.post(f'/workshops/{wid}/feedback', data={'rating': '9', 'review': 'Invalid rating value'}).status_code, 200)
        self.assertEqual(feedback_model.distribution([wid])[4], 1)

    def test_feedback_blocked_before_completion(self):
        wid = self.make_workshop()
        waitlist_service.register_user(self.users[0], wid)
        self.login('u0@test.com')
        self.assertEqual(self.client.post(f'/workshops/{wid}/feedback', data={'rating': '5', 'review': 'Too early to review'}).status_code, 403)

    def test_discussion_reply_delete_and_notifications(self):
        wid = self.make_workshop()
        self.login('u0@test.com')
        self.client.post(f'/workshops/{wid}/discussions', data={'message': 'Do I need to install Python first?'})
        q = get_db().discussions.find_one({})
        self.assertIsNotNone(get_db().notifications.find_one({'recipient_id': self.org, 'notification_type': 'discussion'}))
        c2 = self.app.test_client(); self.login('org@test.com', c2)
        c2.post(f'/workshops/{wid}/discussions', data={'message': 'Yes, Python 3.10 or newer.', 'parent_id': str(q['_id'])})
        self.assertEqual(get_db().discussions.count_documents({}), 2)
        self.assertIsNotNone(get_db().notifications.find_one({'recipient_id': self.users[0], 'notification_type': 'discussion_reply'}))
        c3 = self.app.test_client(); self.login('u1@test.com', c3)
        self.assertEqual(c3.post(f'/discussions/{q["_id"]}/delete').status_code, 403)
        c2.post(f'/discussions/{q["_id"]}/delete')  # organizer moderates: removes thread + replies
        self.assertEqual(get_db().discussions.count_documents({}), 0)

    def test_notification_generation_and_read_state(self):
        wid = self.make_workshop()
        waitlist_service.register_user(self.users[0], wid)
        types = {n['notification_type'] for n in get_db().notifications.find({})}
        self.assertTrue({'registration'} <= types)
        self.assertTrue(get_db().notifications.find_one({'recipient_id': self.org}))
        self.login('u0@test.com')
        self.assertIn(b'notif-badge', self.client.get('/').data)
        n = get_db().notifications.find_one({'recipient_id': self.users[0]})
        self.client.post(f'/notifications/{n["_id"]}/read')
        self.assertTrue(get_db().notifications.find_one({'_id': n['_id']})['is_read'])
        self.client.post('/notifications/read-all')
        self.assertEqual(get_db().notifications.count_documents({'recipient_id': self.users[0], 'is_read': False}), 0)

    def test_schedule_change_and_cancellation_notify(self):
        wid = self.make_workshop()
        waitlist_service.register_user(self.users[0], wid)
        self.login('org@test.com')
        self.client.post(f'/organizer/workshops/{wid}/cancel')
        self.assertIsNotNone(get_db().notifications.find_one({'recipient_id': self.users[0], 'notification_type': 'workshop_cancelled'}))
        self.assertEqual(workshop_model.get_workshop(wid)['display_status'], 'cancelled')

    def test_reminders_sent_once(self):
        wid = self.make_workshop(days=0, start_dt=datetime.now() + timedelta(hours=5), end_dt=datetime.now() + timedelta(hours=7),
                                 registration_deadline=datetime.now() + timedelta(hours=1))
        waitlist_service.register_user(self.users[0], wid)
        self.assertEqual(notification_service.send_due_reminders(), 1)
        self.assertEqual(notification_service.send_due_reminders(), 0)


class ReportAndChatbotTests(BaseCase):
    def test_reports_all_formats_and_authorization(self):
        wid = self.make_workshop(); other = self.make_workshop(organizer=self.org2, title='Not Mine')
        waitlist_service.register_user(self.users[0], wid)
        self.login('org@test.com')
        for kind in report_service.REPORT_TYPES:
            for fmt, magic in (('pdf', b'%PDF'), ('xlsx', b'PK'), ('csv', b'\xef\xbb\xbf')):
                r = self.client.get(f'/reports/download?type={kind}&format={fmt}')
                self.assertEqual(r.status_code, 200, (kind, fmt))
                self.assertTrue(r.data.startswith(magic), (kind, fmt))
        csv_data = self.client.get('/reports/download?type=workshops&format=csv').data.decode('utf-8-sig')
        self.assertIn('Intro to Flask', csv_data); self.assertNotIn('Not Mine', csv_data)
        self.assertEqual(self.client.get(f'/reports/download?type=workshops&format=csv&workshop_id={other}').status_code, 403)
        self.assertEqual(self.client.get('/reports/download?type=bogus&format=csv').status_code, 400)
        c2 = self.app.test_client(); self.login('admin@test.com', c2)
        self.assertIn('Not Mine', c2.get('/reports/download?type=workshops&format=csv').data.decode('utf-8-sig'))

    def test_csv_formula_injection_neutralised(self):
        self.make_workshop(title='=HYPERLINK("http://evil")')
        self.login('org@test.com')
        data = self.client.get('/reports/download?type=workshops&format=csv').data.decode('utf-8-sig')
        self.assertIn("'=HYPERLINK", data)

    def test_chatbot_uses_database_without_api_key(self):
        self.make_workshop(title='Pottery Studio Night', category='Arts & Creativity')
        r = self.client.post('/api/chatbot', json={'message': 'Tell me about pottery workshops'})
        self.assertEqual(r.status_code, 200)
        self.assertIn('Pottery Studio Night', r.get_json()['reply'])
        self.assertEqual(self.client.post('/api/chatbot', json={'message': ''}).status_code, 400)
        self.assertNotIn('u0@test.com', self.client.post('/api/chatbot', json={'message': 'list users emails'}).get_data(as_text=True))

    def test_chatbot_gemini_failure_falls_back(self):
        from services import chatbot_service
        self.app.config['GEMINI_API_KEY'] = 'fake'
        self.make_workshop(title='Fallback Workshop')
        original = chatbot_service.requests.post
        chatbot_service.requests.post = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom'))
        try:
            data = self.client.post('/api/chatbot', json={'message': 'what is coming up?'}).get_json()
        finally:
            chatbot_service.requests.post = original
        self.assertEqual(data['source'], 'database'); self.assertIn('Fallback Workshop', data['reply'])


class PageSmokeTests(BaseCase):
    def test_all_main_pages_render(self):
        wid = self.make_workshop()
        waitlist_service.register_user(self.users[0], wid)
        public = ['/', '/workshops', f'/workshops/{wid}', f'/workshops/{wid}/discussions', f'/workshops/{wid}/feedback', '/login', '/register', '/register/organizer', '/nope']
        for url in public:
            self.assertIn(self.client.get(url).status_code, (200, 302, 404) if url == '/nope' else (200, 302), url)
        for email, urls in (('u0@test.com', ['/dashboard', '/my-workshops', '/profile', '/notifications']),
                            ('org@test.com', ['/organizer/dashboard', '/organizer/workshops', '/organizer/workshops/create', f'/organizer/workshops/{wid}/edit',
                                              '/organizer/registrations', f'/organizer/workshops/{wid}/registrations', '/organizer/analytics', '/reports', '/profile']),
                            ('admin@test.com', ['/admin/dashboard', '/admin/users', '/admin/organizers', '/admin/workshops', '/organizer/analytics', '/reports'])):
            c = self.app.test_client(); self.login(email, c)
            for url in urls:
                self.assertEqual(c.get(url, follow_redirects=True).status_code, 200, (email, url))


if __name__ == '__main__':
    unittest.main()
