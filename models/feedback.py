"""Feedback / rating logic."""
from datetime import datetime

from pymongo.errors import DuplicateKeyError

from db import get_db
from models import registration as registration_model
from models import user as user_model


def _c():
    return get_db().feedback


def get(user_id, workshop_id):
    return _c().find_one({'user_id': user_id, 'workshop_id': workshop_id})


def is_eligible(user_id, workshop):
    """Only registered participants of a completed workshop (not marked absent) may review it."""
    if workshop['display_status'] != 'completed':
        return False, 'Feedback opens once the workshop has been completed.'
    reg = registration_model.get(user_id, workshop['_id'])
    if not reg or reg['registration_status'] != 'registered':
        return False, 'Only participants who were registered for this workshop can leave feedback.'
    if reg.get('attended') is False:
        return False, 'You were marked absent for this workshop, so feedback is not available.'
    return True, ''


def submit(user_id, workshop_id, rating, review):
    """Create or update the user's single review for the workshop."""
    now = datetime.now()
    res = _c().update_one({'user_id': user_id, 'workshop_id': workshop_id},
                          {'$set': {'rating': rating, 'review': review, 'updated_at': now},
                           '$setOnInsert': {'created_at': now}}, upsert=True)
    refresh_rating(workshop_id)
    return res.upserted_id is not None


def refresh_rating(workshop_id):
    ratings = [f['rating'] for f in _c().find({'workshop_id': workshop_id}, {'rating': 1})]
    avg = round(sum(ratings) / len(ratings), 2) if ratings else 0.0
    get_db().workshops.update_one({'_id': workshop_id}, {'$set': {'rating_avg': avg, 'rating_count': len(ratings)}})


def distribution(workshop_ids):
    """Rating distribution {5: n, ..., 1: n} across one or many workshops."""
    dist = {i: 0 for i in range(5, 0, -1)}
    for f in _c().find({'workshop_id': {'$in': list(workshop_ids)}}, {'rating': 1}):
        dist[f['rating']] += 1
    return dist


def list_for(workshop_ids, limit=None):
    items = list(_c().find({'workshop_id': {'$in': list(workshop_ids)}}).sort('created_at', -1))
    if limit:
        items = items[:limit]
    users = user_model.names_by_ids([f['user_id'] for f in items])
    titles = {w['_id']: w['title'] for w in get_db().workshops.find({'_id': {'$in': list(workshop_ids)}}, {'title': 1})}
    for f in items:
        f['user'] = users.get(f['user_id'], {'name': 'Former participant'})
        f['workshop_title'] = titles.get(f['workshop_id'], '')
    return items


def overall_average(workshop_ids=None):
    query = {} if workshop_ids is None else {'workshop_id': {'$in': list(workshop_ids)}}
    ratings = [f['rating'] for f in _c().find(query, {'rating': 1})]
    return round(sum(ratings) / len(ratings), 2) if ratings else 0.0


def trend(workshop_ids):
    """Average rating and review count per day (chronological) for the trend chart."""
    days = {}
    for f in _c().find({'workshop_id': {'$in': list(workshop_ids)}}).sort('created_at', 1):
        days.setdefault(f['created_at'].strftime('%d %b'), []).append(f['rating'])
    return [{'label': k, 'avg': round(sum(v) / len(v), 2), 'count': len(v)} for k, v in days.items()]


def testimonials(limit=3):
    items = list(_c().find({'rating': {'$gte': 4}, 'review': {'$regex': '.{20,}'}}).sort('created_at', -1).limit(limit))
    users = user_model.names_by_ids([f['user_id'] for f in items])
    titles = {w['_id']: w['title'] for w in get_db().workshops.find({'_id': {'$in': [f['workshop_id'] for f in items]}}, {'title': 1})}
    for f in items:
        f['user'] = users.get(f['user_id'], {'name': 'Participant'})
        f['workshop_title'] = titles.get(f['workshop_id'], '')
    return items


def delete_for_user(user_id):
    ws = {f['workshop_id'] for f in _c().find({'user_id': user_id})}
    _c().delete_many({'user_id': user_id})
    for wid in ws:
        refresh_rating(wid)
