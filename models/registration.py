"""Read helpers for the `registrations` collection (write logic lives in services/waitlist_service.py)."""
from db import get_db
from models import workshop as workshop_model
from models import user as user_model


def _c():
    return get_db().registrations


def get(user_id, workshop_id):
    return _c().find_one({'user_id': user_id, 'workshop_id': workshop_id})


def count(workshop_id, status):
    return _c().count_documents({'workshop_id': workshop_id, 'registration_status': status})


def for_user(user_id):
    """All registrations of a user, each with its workshop attached, nearest workshop first."""
    regs = list(_c().find({'user_id': user_id}))
    ws = {w['_id']: workshop_model.attach(w) for w in get_db().workshops.find({'_id': {'$in': [r['workshop_id'] for r in regs]}})}
    out = []
    for r in regs:
        if r['workshop_id'] in ws:
            r['workshop'] = ws[r['workshop_id']]
            out.append(r)
    return sorted(out, key=lambda r: r['workshop']['start_dt'])


def for_workshop(workshop_id, statuses=('registered',)):
    regs = list(_c().find({'workshop_id': workshop_id, 'registration_status': {'$in': list(statuses)}}))
    users = user_model.names_by_ids([r['user_id'] for r in regs])
    for r in regs:
        r['user'] = users.get(r['user_id'], {'name': '(deleted user)', 'email': '', 'phone': ''})
    key = (lambda r: (r.get('waiting_list_position') or 0, r['registration_date']))
    return sorted(regs, key=key if 'waitlisted' in statuses and len(statuses) == 1 else (lambda r: r['registration_date']))


def total_registered(workshop_ids=None):
    query = {'registration_status': 'registered'}
    if workshop_ids is not None:
        query['workshop_id'] = {'$in': list(workshop_ids)}
    return _c().count_documents(query)


def distinct_participants(workshop_ids):
    return len(_c().distinct('user_id', {'workshop_id': {'$in': list(workshop_ids)}, 'registration_status': 'registered'}))
