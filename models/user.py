"""Data access for the `users` collection."""
import re
from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db
from utils import to_oid

ROLES = ('user', 'organizer', 'admin')


def _c():
    return get_db().users


def create_user(name, email, password, role='user', phone='', account_status='active'):
    doc = {
        'name': name, 'email': email.lower(), 'password_hash': generate_password_hash(password),
        'role': role, 'profile_image': None, 'phone': phone, 'created_at': datetime.now(),
        'account_status': account_status,
    }
    return _c().insert_one(doc).inserted_id  # raises DuplicateKeyError for an existing email


def get_user(uid):
    oid = to_oid(uid) if not hasattr(uid, 'binary') else uid
    return _c().find_one({'_id': oid}) if oid else None


def get_by_email(email):
    return _c().find_one({'email': str(email).lower()})


def check_login(email, password):
    user = get_by_email(email)
    if user and check_password_hash(user['password_hash'], password):
        return user
    return None


def update_user(uid, fields):
    return _c().update_one({'_id': uid}, {'$set': fields})


def set_password(uid, password):
    update_user(uid, {'password_hash': generate_password_hash(password)})


def verify_password(user, password):
    return check_password_hash(user['password_hash'], password)


def delete_user(uid):
    _c().delete_one({'_id': uid})


def list_users(role=None, q=''):
    query = {}
    if role in ROLES:
        query['role'] = role
    if q:
        rx = {'$regex': re.escape(q), '$options': 'i'}
        query['$or'] = [{'name': rx}, {'email': rx}]
    return list(_c().find(query).sort('created_at', -1))


def count(role=None, status=None):
    query = {}
    if role:
        query['role'] = role
    if status:
        query['account_status'] = status
    return _c().count_documents(query)


def names_by_ids(ids):
    return {u['_id']: u for u in _c().find({'_id': {'$in': list(ids)}})}
