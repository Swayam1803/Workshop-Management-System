"""Registration, cancellation and waiting-list logic.

Overbooking protection: the seat counter `seats_left` is decremented with a single atomic
MongoDB update that only matches while `seats_left > 0`, so simultaneous requests can never
take more seats than exist. A unique index on (user_id, workshop_id) prevents duplicates.
"""
from datetime import datetime

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from db import get_db
from models import user as user_model
from models import workshop as workshop_model
from services import notification_service as ns

ACTIVE = ['registered', 'waitlisted']


def _result(ok, status, message, position=None):
    return {'ok': ok, 'status': status, 'message': message, 'position': position}


def _release_seat(wid):
    get_db().workshops.update_one({'_id': wid}, {'$inc': {'seats_left': 1}})


def _take_seat(wid):
    return get_db().workshops.update_one(
        {'_id': wid, 'status': {'$ne': 'cancelled'}, 'seats_left': {'$gt': 0}},
        {'$inc': {'seats_left': -1}}).matched_count == 1


def renumber_waitlist(wid):
    """Keep waiting-list positions contiguous (1..n) in order of joining."""
    regs = get_db().registrations
    rows = regs.find({'workshop_id': wid, 'registration_status': 'waitlisted'}).sort([('registration_date', 1), ('_id', 1)])
    for pos, r in enumerate(list(rows), 1):
        if r.get('waiting_list_position') != pos:
            regs.update_one({'_id': r['_id']}, {'$set': {'waiting_list_position': pos}})


def register_user(user_id, wid):
    db = get_db()
    w = workshop_model.get_workshop(wid)
    if not w:
        return _result(False, 'error', 'Workshop not found.')
    blocker = workshop_model.registration_blocker(w)
    if blocker:
        return _result(False, 'error', blocker)
    regs = db.registrations
    existing = regs.find_one({'user_id': user_id, 'workshop_id': wid})
    if existing and existing['registration_status'] in ACTIVE:
        return _result(False, 'error', 'You are already registered (or on the waiting list) for this workshop.')

    seat = _take_seat(wid)  # atomic: succeeds only while seats remain
    status = 'registered' if seat else 'waitlisted'
    fields = {'registration_date': datetime.now(), 'registration_status': status,
              'waiting_list_position': None, 'attended': None}
    try:
        if existing:
            if regs.update_one({'_id': existing['_id'], 'registration_status': 'cancelled'},
                               {'$set': fields}).matched_count != 1:
                raise DuplicateKeyError('concurrent registration')
        else:
            regs.insert_one({'user_id': user_id, 'workshop_id': wid, **fields})
    except DuplicateKeyError:
        if seat:
            _release_seat(wid)
        return _result(False, 'error', 'You are already registered (or on the waiting list) for this workshop.')

    user = user_model.get_user(user_id)
    if status == 'registered':
        ns.notify(user_id, f'You are registered for "{w["title"]}" on {w["date"]} at {w["start_time"]}.',
                  'registration', wid)
        ns.notify_organizer(w, f'{user["name"]} registered for "{w["title"]}".', 'registration')
        return _result(True, 'registered', f'You are registered for "{w["title"]}". A confirmation was added to your notifications.')
    renumber_waitlist(wid)
    position = regs.find_one({'user_id': user_id, 'workshop_id': wid})['waiting_list_position']
    ns.notify(user_id, f'"{w["title"]}" is full. You are #{position} on the waiting list.', 'waitlist', wid)
    ns.notify_organizer(w, f'{user["name"]} joined the waiting list for "{w["title"]}" (#{position}).', 'waitlist')
    return _result(True, 'waitlisted', f'The workshop is full - you have joined the waiting list at position #{position}.', position)


def promote_waitlist(wid):
    """Give free seats to the next people in the queue. Returns promoted user ids."""
    db = get_db()
    w = workshop_model.get_workshop(wid)
    if not w or w['display_status'] != 'upcoming':
        return []
    promoted = []
    while True:
        nxt = db.registrations.find_one({'workshop_id': wid, 'registration_status': 'waitlisted'},
                                        sort=[('registration_date', 1), ('_id', 1)])
        if not nxt or not _take_seat(wid):
            break
        done = db.registrations.update_one({'_id': nxt['_id'], 'registration_status': 'waitlisted'},
                                           {'$set': {'registration_status': 'registered', 'waiting_list_position': None,
                                                     'promoted_at': datetime.now()}})
        if done.matched_count == 0:  # lost a race with a cancellation: give the seat back
            _release_seat(wid)
            continue
        promoted.append(nxt['user_id'])
        ns.notify(nxt['user_id'], f'Good news! A seat opened up - you are now registered for "{w["title"]}".',
                  'waitlist_promotion', wid)
    if promoted:
        renumber_waitlist(wid)
    return promoted


def cancel_registration(user_id, wid, by_organizer=False):
    db = get_db()
    w = workshop_model.get_workshop(wid)
    if not w:
        return _result(False, 'error', 'Workshop not found.')
    if w['display_status'] in ('ongoing', 'completed'):
        return _result(False, 'error', 'Registrations cannot be cancelled once the workshop has started.')
    prev = db.registrations.find_one_and_update(
        {'user_id': user_id, 'workshop_id': wid, 'registration_status': {'$in': ACTIVE}},
        {'$set': {'registration_status': 'cancelled', 'waiting_list_position': None, 'cancelled_at': datetime.now()}},
        return_document=ReturnDocument.BEFORE)
    if not prev:
        return _result(False, 'error', 'No active registration found.')
    if prev['registration_status'] == 'registered':
        _release_seat(wid)
        promote_waitlist(wid)
    else:
        renumber_waitlist(wid)
    user = user_model.get_user(user_id)
    name = user['name'] if user else 'A participant'
    if by_organizer:
        ns.notify(user_id, f'Your registration for "{w["title"]}" was removed by the organizer.', 'cancellation', wid)
    else:
        ns.notify(user_id, f'Your registration for "{w["title"]}" has been cancelled.', 'cancellation', wid)
        ns.notify_organizer(w, f'{name} cancelled their registration for "{w["title"]}".', 'cancellation')
    return _result(True, 'cancelled', 'Your registration has been cancelled.')


def purge_user_registrations(user_id):
    """Used when an account is deleted: frees seats and promotes waiting-list members."""
    for r in list(get_db().registrations.find({'user_id': user_id, 'registration_status': {'$in': ACTIVE}})):
        cancel_registration(user_id, r['workshop_id'])
    get_db().registrations.delete_many({'user_id': user_id})
