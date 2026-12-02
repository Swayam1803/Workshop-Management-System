"""OPTIONAL: add demo accounts and workshops so the site is not empty while you explore.

Usage:  python seed_demo.py
Creates organizer demo.organizer@example.com and participant demo.user@example.com
(password: Demo12345). Delete these demo accounts from the admin panel before real use.
"""
from datetime import datetime, timedelta

from pymongo.errors import DuplicateKeyError

from app import create_app
from models import user as user_model
from models import workshop as workshop_model

PASSWORD = 'Demo12345'
DEMO = [
    ('Python for Beginners', 'Technology', 'Dr. Meera Rao', 'Online', 'Online', 25, 3),
    ('UX Design Sprint', 'Design', 'Arjun Mehta', 'Offline', 'Design Lab, Block B', 12, 6),
    ('Public Speaking Essentials', 'Personal Development', 'Sara Khan', 'Hybrid', 'Seminar Hall 2', 40, 9),
    ('Data Visualisation with Chart.js', 'Technology', 'Dr. Meera Rao', 'Online', 'Online', 2, 12),
]


def main():
    app = create_app()
    with app.app_context():
        try:
            org = user_model.create_user('Demo Organizer', 'demo.organizer@example.com', PASSWORD, role='organizer')
            user_model.create_user('Demo Participant', 'demo.user@example.com', PASSWORD)
        except DuplicateKeyError:
            org = user_model.get_by_email('demo.organizer@example.com')['_id']
            print('Demo accounts already exist - only adding workshops.')
        for title, cat, instructor, mode, venue, cap, days in DEMO:
            start = (datetime.now() + timedelta(days=days)).replace(hour=15, minute=0, second=0, microsecond=0)
            data = {'title': title, 'description': f'{title}: a hands-on session led by {instructor}. Bring a laptop and curiosity.',
                    'category': cat, 'instructor': instructor, 'mode': mode, 'venue': venue,
                    'meeting_link': 'https://meet.example.com/demo' if mode != 'Offline' else '',
                    'date': start.strftime('%Y-%m-%d'), 'start_time': '15:00', 'end_time': '17:00', 'start_dt': start,
                    'end_dt': start + timedelta(hours=2), 'max_capacity': cap, 'registration_deadline': start - timedelta(hours=3)}
            workshop_model.create_workshop(data, org)
        print(f'Done. Log in as demo.organizer@example.com or demo.user@example.com (password: {PASSWORD}).')


if __name__ == '__main__':
    main()
