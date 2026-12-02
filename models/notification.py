"""In-app notifications."""
from datetime import datetime

from db import get_db


def _c():
    return get_db().notifications


def _doc(recipient_id, message, ntype, workshop_id):
    return {'recipient_id': recipient_id, 'message': message, 'notification_type': ntype,
            'related_workshop_id': workshop_id, 'is_read': False, 'created_at': datetime.now()}


def create(recipient_id, message, ntype, workshop_id=None):
    return _c().insert_one(_doc(recipient_id, message, ntype, workshop_id)).inserted_id


def create_many(recipient_ids, message, ntype, workshop_id=None):
    docs = [_doc(r, message, ntype, workshop_id) for r in recipient_ids]
    if docs:
        _c().insert_many(docs)


def list_for_user(uid, limit=50, skip=0):
    return list(_c().find({'recipient_id': uid}).sort('created_at', -1).skip(skip).limit(limit))


def count_for_user(uid):
    return _c().count_documents({'recipient_id': uid})


def unread_count(uid):
    return _c().count_documents({'recipient_id': uid, 'is_read': False})


def mark_read(nid, uid):
    return _c().update_one({'_id': nid, 'recipient_id': uid}, {'$set': {'is_read': True}}).matched_count == 1


def mark_all_read(uid):
    _c().update_many({'recipient_id': uid, 'is_read': False}, {'$set': {'is_read': True}})
