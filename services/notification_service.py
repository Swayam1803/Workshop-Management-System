"""Creates in-app notifications (and optional emails) and sends workshop reminders."""
from datetime import datetime, timedelta

from flask import current_app

from db import get_db
from models import notification as notification_model
from models import user as user_model
from services import email_service


def notify(recipient_id, message, ntype, workshop_id=None, email=True):
    notification_model.create(recipient_id, message, ntype, workshop_id)
    if email and email_service.is_configured():
        user = user_model.get_user(recipient_id)
        if user:
            email_service.send_email(user['email'], 'Workshop Management System update',
                                     f"Hello {user['name']},\n\n{message}\n\n- Workshop Management System")


def notify_many(recipient_ids, message, ntype, workshop_id=None, email=False):
    recipient_ids = list(recipient_ids)
    if email:
        for rid in recipient_ids:
            notify(rid, message, ntype, workshop_id, email=True)
    else:
        notification_model.create_many(recipient_ids, message, ntype, workshop_id)


def notify_organizer(workshop, message, ntype):
    notify(workshop['organizer_id'], message, ntype, workshop['_id'], email=False)


def participants_of(workshop_id, include_waitlist=False):
    statuses = ['registered', 'waitlisted'] if include_waitlist else ['registered']
    return [r['user_id'] for r in get_db().registrations.find(
        {'workshop_id': workshop_id, 'registration_status': {'$in': statuses}}, {'user_id': 1})]


def announce_new_workshop(workshop):
    ids = [u['_id'] for u in get_db().users.find({'role': 'user', 'account_status': 'active'}, {'_id': 1})]
    notify_many(ids, f'New workshop announced: "{workshop["title"]}" on {workshop["date"]}.',
                'new_workshop', workshop['_id'])


def send_due_reminders():
    """Remind registered participants about workshops starting soon (each workshop only once)."""
    db = get_db()
    now = datetime.now()
    horizon = now + timedelta(hours=current_app.config.get('REMINDER_HOURS', 24))
    sent = 0
    due = db.workshops.find({'status': {'$ne': 'cancelled'}, 'reminder_sent': {'$ne': True},
                             'start_dt': {'$gt': now, '$lte': horizon}})
    for w in list(due):
        claimed = db.workshops.update_one({'_id': w['_id'], 'reminder_sent': {'$ne': True}},
                                          {'$set': {'reminder_sent': True}}).matched_count
        if not claimed:
            continue
        for uid in participants_of(w['_id']):
            notify(uid, f'Reminder: "{w["title"]}" starts on {w["date"]} at {w["start_time"]}.', 'reminder', w['_id'])
            sent += 1
    return sent
