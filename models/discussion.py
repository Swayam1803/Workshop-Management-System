"""Workshop discussion threads (questions and replies)."""
from datetime import datetime

from db import get_db
from models import user as user_model


def _c():
    return get_db().discussions


def add(workshop_id, user_id, message, parent_id=None):
    return _c().insert_one({'workshop_id': workshop_id, 'user_id': user_id, 'message': message,
                            'parent_id': parent_id, 'created_at': datetime.now()}).inserted_id


def get(did):
    return _c().find_one({'_id': did})


def threads(workshop_id):
    """Top-level questions (newest first), each with its replies (oldest first)."""
    items = list(_c().find({'workshop_id': workshop_id}).sort('created_at', 1))
    users = user_model.names_by_ids({d['user_id'] for d in items})
    by_parent, top = {}, []
    for d in items:
        d['author'] = users.get(d['user_id'], {'name': 'Deleted user', 'role': 'user'})
        if d['parent_id']:
            by_parent.setdefault(d['parent_id'], []).append(d)
        else:
            top.append(d)
    for d in top:
        d['replies'] = by_parent.get(d['_id'], [])
    return list(reversed(top))


def delete(did):
    _c().delete_many({'$or': [{'_id': did}, {'parent_id': did}]})


def count(workshop_id):
    return _c().count_documents({'workshop_id': workshop_id})
