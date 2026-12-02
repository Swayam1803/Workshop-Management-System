"""Registration, login and logout."""
import time
from collections import defaultdict, deque

from flask import Blueprint, flash, redirect, render_template, request, session, url_for, g
from pymongo.errors import DuplicateKeyError

from db import get_db
from models import user as user_model
from services import notification_service as ns
from utils import EMAIL_RE, PHONE_RE, clean, login_required, password_error, safe_next

bp = Blueprint('auth', __name__)

_attempts = defaultdict(deque)  # simple in-memory brute-force protection
MAX_ATTEMPTS, WINDOW = 5, 600


def _blocked(key):
    q = _attempts[key]
    while q and time.time() - q[0] > WINDOW:
        q.popleft()
    return len(q) >= MAX_ATTEMPTS


def _validate(form):
    data = {'name': clean(form.get('name'), 80), 'email': clean(form.get('email'), 120).lower(),
            'phone': clean(form.get('phone'), 20)}
    pw, errors = form.get('password', ''), []
    if len(data['name']) < 2:
        errors.append('Please enter your full name.')
    if not EMAIL_RE.match(data['email']):
        errors.append('Please enter a valid email address.')
    if data['phone'] and not PHONE_RE.match(data['phone']):
        errors.append('Phone number may only contain digits, spaces, + - ( ).')
    if password_error(pw):
        errors.append(password_error(pw))
    elif pw != form.get('confirm_password', ''):
        errors.append('Passwords do not match.')
    return data, pw, errors


def _register(role):
    if g.user:
        return redirect(url_for('user.dashboard'))
    is_org = role == 'organizer'
    if request.method == 'POST':
        data, pw, errors = _validate(request.form)
        if not errors:
            try:
                user_model.create_user(data['name'], data['email'], pw, role=role, phone=data['phone'],
                                       account_status='pending' if is_org else 'active')
            except DuplicateKeyError:
                errors.append('An account with this email already exists.')
        if errors:
            for e in errors:
                flash(e, 'error')
            return render_template('register.html', is_org=is_org, form=data), 400
        if is_org:
            admins = [a['_id'] for a in get_db().users.find({'role': 'admin'}, {'_id': 1})]
            ns.notify_many(admins, f'New organizer account awaiting approval: {data["name"]}.', 'system')
            flash('Organizer request submitted. An administrator must approve your account before you can log in.', 'success')
        else:
            flash('Account created! You can now log in.', 'success')
        return redirect(url_for('auth.login'))
    return render_template('register.html', is_org=is_org, form={})


@bp.route('/register', methods=['GET', 'POST'])
def register():
    return _register('user')


@bp.route('/register/organizer', methods=['GET', 'POST'])
def register_organizer():
    return _register('organizer')


@bp.route('/login', methods=['GET', 'POST'])
def login():
    if g.user:
        return redirect(url_for('user.dashboard'))
    if request.method == 'POST':
        email = clean(request.form.get('email'), 120).lower()
        password = request.form.get('password', '')
        key = f'{request.remote_addr}|{email}'
        if _blocked(key):
            flash('Too many failed attempts. Please wait a few minutes and try again.', 'error')
            return render_template('login.html', email=email), 429
        user = user_model.check_login(email, password)
        if not user:
            _attempts[key].append(time.time())
            flash('Invalid email or password.', 'error')
            return render_template('login.html', email=email), 401
        if user['account_status'] == 'pending':
            flash('Your account is still awaiting administrator approval.', 'warning')
            return render_template('login.html', email=email), 403
        if user['account_status'] != 'active':
            flash('Your account has been deactivated. Please contact an administrator.', 'error')
            return render_template('login.html', email=email), 403
        _attempts.pop(key, None)
        session.clear()
        session['user_id'] = str(user['_id'])
        session.permanent = True
        flash(f'Welcome back, {user["name"].split()[0]}!', 'success')
        return redirect(safe_next(request.args.get('next')) or url_for('user.dashboard'))
    return render_template('login.html', email='')


@bp.route('/logout', methods=['POST'])
@login_required
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('workshops.index'))
