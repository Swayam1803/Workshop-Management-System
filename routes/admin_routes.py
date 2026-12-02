"""Admin dashboard, user management and workshop oversight."""
from collections import Counter
from datetime import datetime, timedelta

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from pymongo.errors import DuplicateKeyError

from db import get_db
from models import discussion as discussion_model
from models import feedback as feedback_model
from models import registration as registration_model
from models import user as user_model
from models import workshop as workshop_model
from services import waitlist_service
from utils import EMAIL_RE, PHONE_RE, clean, password_error, remove_upload, role_required, to_oid

bp = Blueprint('admin', __name__, url_prefix='/admin')


@bp.route('/dashboard')
@role_required('admin')
def dashboard():
    db = get_db()
    ws = workshop_model.list_all(status='all')
    status_count = Counter(w['display_status'] for w in ws)
    cat_count = Counter(w['category'] for w in ws)
    since = datetime.now() - timedelta(days=13)
    per_day = Counter(r['registration_date'].strftime('%d %b') for r in db.registrations.find(
        {'registration_date': {'$gte': since}, 'registration_status': 'registered'}, {'registration_date': 1}))
    days = [(since + timedelta(days=i)).strftime('%d %b') for i in range(14)]
    top = sorted(ws, key=lambda w: w['registered_count'], reverse=True)[:6]
    ids = [w['_id'] for w in ws]
    stats = {'users': user_model.count('user'), 'organizers': user_model.count('organizer', 'active'),
             'workshops': len(ws), 'registrations': registration_model.total_registered(),
             'upcoming': status_count['upcoming'], 'completed': status_count['completed'],
             'rating': feedback_model.overall_average()}
    charts = {
        'status': {'labels': [s.title() for s in ('upcoming', 'ongoing', 'completed', 'cancelled')],
                   'datasets': [{'label': 'Workshops', 'data': [status_count[s] for s in ('upcoming', 'ongoing', 'completed', 'cancelled')]}]},
        'category': {'labels': list(cat_count.keys()), 'datasets': [{'label': 'Workshops', 'data': list(cat_count.values())}]},
        'regs': {'labels': days, 'datasets': [{'label': 'Registrations', 'data': [per_day[d] for d in days]}]},
        'ratings': {'labels': ['5★', '4★', '3★', '2★', '1★'], 'datasets': [{'label': 'Reviews', 'data': list(feedback_model.distribution(ids).values())}]},
        'top': {'labels': [w['title'][:22] for w in top], 'datasets': [{'label': 'Registered', 'data': [w['registered_count'] for w in top]}]},
    }
    recent = list(db.registrations.find({}).sort('registration_date', -1).limit(8))
    users = user_model.names_by_ids([r['user_id'] for r in recent])
    titles = {w['_id']: w['title'] for w in ws}
    for r in recent:
        r['user'] = users.get(r['user_id'], {'name': 'Deleted user'})
        r['title'] = titles.get(r['workshop_id'], 'Deleted workshop')
    pending = list(db.users.find({'role': 'organizer', 'account_status': 'pending'}))
    return render_template('admin_dashboard.html', stats=stats, charts=charts, recent=recent, pending=pending)


def _users_page(role, template_title):
    q = clean(request.args.get('q'), 80)
    users = user_model.list_users(role=role, q=q)
    return render_template('manage_users.html', users=users, role_filter=role, title=template_title, q=q)


@bp.route('/users')
@role_required('admin')
def users():
    return _users_page('user', 'Manage users')


@bp.route('/organizers')
@role_required('admin')
def organizers():
    return _users_page('organizer', 'Manage organizers')


@bp.route('/users/add', methods=['POST'])
@role_required('admin')
def add_organizer():
    name, email = clean(request.form.get('name'), 80), clean(request.form.get('email'), 120).lower()
    phone, pw = clean(request.form.get('phone'), 20), request.form.get('password', '')
    err = None
    if len(name) < 2 or not EMAIL_RE.match(email):
        err = 'Please provide a valid name and email.'
    elif phone and not PHONE_RE.match(phone):
        err = 'Invalid phone number.'
    else:
        err = password_error(pw)
    if err:
        flash(err, 'error')
    else:
        try:
            user_model.create_user(name, email, pw, role='organizer', phone=phone)
            flash(f'Organizer account created for {name}.', 'success')
        except DuplicateKeyError:
            flash('An account with this email already exists.', 'error')
    return redirect(url_for('admin.organizers'))


def _target(uid):
    u = user_model.get_user(uid)
    if not u or u['role'] == 'admin' and u['_id'] != g.user['_id']:
        return None
    return u


@bp.route('/users/<uid>/edit', methods=['POST'])
@role_required('admin')
def edit_user(uid):
    u = _target(uid)
    back = redirect(request.referrer or url_for('admin.users'))
    if not u:
        flash('User not found.', 'error')
        return back
    name, email, phone = clean(request.form.get('name'), 80), clean(request.form.get('email'), 120).lower(), clean(request.form.get('phone'), 20)
    role = request.form.get('role')
    if len(name) < 2 or not EMAIL_RE.match(email) or (phone and not PHONE_RE.match(phone)):
        flash('Please provide a valid name, email and phone number.', 'error')
        return back
    fields = {'name': name, 'email': email, 'phone': phone}
    if u['role'] != 'admin' and role in ('user', 'organizer'):
        fields['role'] = role
    try:
        user_model.update_user(u['_id'], fields)
        flash('User updated.', 'success')
    except DuplicateKeyError:
        flash('Another account already uses this email.', 'error')
    return back


@bp.route('/users/<uid>/toggle', methods=['POST'])
@role_required('admin')
def toggle_user(uid):
    u = _target(uid)
    if not u or u['_id'] == g.user['_id']:
        flash('You cannot change this account.', 'error')
    else:
        new = 'inactive' if u['account_status'] == 'active' else 'active'
        user_model.update_user(u['_id'], {'account_status': new})
        flash(f'{u["name"]} is now {new}.', 'success')
    return redirect(request.referrer or url_for('admin.users'))


@bp.route('/users/<uid>/delete', methods=['POST'])
@role_required('admin')
def delete_user(uid):
    u = _target(uid)
    back = redirect(request.referrer or url_for('admin.users'))
    if not u or u['_id'] == g.user['_id']:
        flash('You cannot delete this account.', 'error')
    elif get_db().workshops.count_documents({'organizer_id': u['_id']}):
        flash('This organizer still owns workshops. Delete or cancel those workshops first.', 'error')
    else:
        waitlist_service.purge_user_registrations(u['_id'])
        feedback_model.delete_for_user(u['_id'])
        db = get_db()
        for d in list(db.discussions.find({'user_id': u['_id']})):
            discussion_model.delete(d['_id'])
        db.notifications.delete_many({'recipient_id': u['_id']})
        remove_upload(u.get('profile_image'))
        user_model.delete_user(u['_id'])
        flash('Account deleted.', 'success')
    return back


@bp.route('/workshops')
@role_required('admin')
def workshops():
    q, status = clean(request.args.get('q'), 80), clean(request.args.get('status'), 12) or 'all'
    items = workshop_model.list_all(q=q, status=status)
    orgs = user_model.names_by_ids({w['organizer_id'] for w in items})
    for w in items:
        w['organizer_name'] = orgs.get(w['organizer_id'], {}).get('name', 'Unknown')
    return render_template('manage_workshops.html', workshops=items, q=q, status=status, status_filters=workshop_model.STATUS_FILTERS)
