"""Shared helpers: auth decorators, CSRF, validation, image uploads and Jinja filters."""
import os
import re
import secrets
import uuid
from datetime import datetime
from functools import wraps

from bson import ObjectId
from bson.errors import InvalidId
from flask import abort, current_app, flash, g, redirect, request, session, url_for

EMAIL_RE = re.compile(r'^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$')
PHONE_RE = re.compile(r'^[0-9+\-\s()]{7,20}$')
_CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


# ---------------------------------------------------------------- input helpers
def to_oid(value):
    """Convert to ObjectId or return None (prevents injection of query operators)."""
    if isinstance(value, ObjectId):
        return value
    if not isinstance(value, str):
        return None
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def clean(value, max_len=500):
    """Always returns a plain, trimmed string (never a dict/list) without control characters."""
    if not isinstance(value, (str, int, float)):
        return ''
    return _CTRL.sub('', str(value)).strip()[:max_len]


def password_error(pw):
    if len(pw) < 8:
        return 'Password must be at least 8 characters long.'
    if not re.search(r'[A-Za-z]', pw) or not re.search(r'\d', pw):
        return 'Password must contain both letters and numbers.'
    return None


def safe_next(target):
    if target and target.startswith('/') and not target.startswith('//') and '\\' not in target:
        return target
    return None


# ---------------------------------------------------------------- CSRF
def csrf_token():
    if '_csrf' not in session:
        session['_csrf'] = secrets.token_hex(16)
    return session['_csrf']


def check_csrf():
    if not current_app.config.get('CSRF_ENABLED', True):
        return
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        sent = request.form.get('csrf_token') or request.headers.get('X-CSRFToken') or ''
        expected = session.get('_csrf', '')
        if not expected or not secrets.compare_digest(sent.encode(), expected.encode()):
            abort(400, 'Your session expired or the form was invalid. Please go back, refresh the page and try again.')


# ---------------------------------------------------------------- authorization
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.get('user'):
            flash('Please log in to continue.', 'warning')
            return redirect(url_for('auth.login', next=request.full_path.rstrip('?')))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.get('user'):
                flash('Please log in to continue.', 'warning')
                return redirect(url_for('auth.login', next=request.full_path.rstrip('?')))
            if g.user['role'] not in roles:
                abort(403, 'You do not have permission to access this page.')
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ---------------------------------------------------------------- uploads
def _looks_like_image(header):
    return (header.startswith(b'\x89PNG') or header[:3] == b'\xff\xd8\xff' or header[:4] == b'GIF8'
            or (header[:4] == b'RIFF' and header[8:12] == b'WEBP'))


def save_image(file_storage, subfolder):
    """Validate and store an uploaded image. Returns a static-relative path or None."""
    if not file_storage or not file_storage.filename:
        return None
    name = file_storage.filename
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if ext not in current_app.config['ALLOWED_IMAGE_EXTENSIONS']:
        raise ValueError('Only PNG, JPG, GIF or WEBP images are allowed.')
    header = file_storage.stream.read(12)
    file_storage.stream.seek(0)
    if not _looks_like_image(header):
        raise ValueError('The uploaded file is not a valid image.')
    folder = os.path.join(current_app.config['UPLOAD_FOLDER'], subfolder)
    os.makedirs(folder, exist_ok=True)
    filename = f'{uuid.uuid4().hex}.{ext}'  # never trust the user-supplied file name
    file_storage.save(os.path.join(folder, filename))
    return f'uploads/{subfolder}/{filename}'


def remove_upload(rel_path):
    if rel_path and rel_path.startswith('uploads/') and '..' not in rel_path:
        full = os.path.join(current_app.static_folder, rel_path)
        if os.path.isfile(full):
            try:
                os.remove(full)
            except OSError:
                pass


# ---------------------------------------------------------------- Jinja filters
CATEGORY_ICONS = {
    'Technology': 'fa-laptop-code', 'Business': 'fa-briefcase', 'Design': 'fa-pen-ruler',
    'Science': 'fa-flask', 'Arts & Creativity': 'fa-palette', 'Health & Wellness': 'fa-heart-pulse',
    'Personal Development': 'fa-seedling', 'Career & Skills': 'fa-user-graduate', 'Other': 'fa-star',
}
STATUS_COLORS = {'upcoming': 'primary', 'ongoing': 'success', 'completed': 'secondary', 'cancelled': 'danger',
                 'registered': 'success', 'waitlisted': 'warning', 'active': 'success', 'pending': 'warning',
                 'inactive': 'danger'}


def register_template_helpers(app):
    @app.template_filter('pdate')
    def pdate(value):
        if isinstance(value, str):
            try:
                value = datetime.strptime(value, '%Y-%m-%d')
            except ValueError:
                return value
        return value.strftime('%d %b %Y') if value else ''

    @app.template_filter('ptime')
    def ptime(value):
        try:
            return datetime.strptime(value, '%H:%M').strftime('%I:%M %p').lstrip('0')
        except (ValueError, TypeError):
            return value or ''

    @app.template_filter('pdatetime')
    def pdatetime(value):
        return value.strftime('%d %b %Y, %I:%M %p').replace(' 0', ' ') if value else ''

    @app.template_filter('dtlocal')
    def dtlocal(value):
        return value.strftime('%Y-%m-%dT%H:%M') if value else ''

    @app.template_filter('timeago')
    def timeago(value):
        if not value:
            return ''
        secs = int((datetime.now() - value).total_seconds())
        if secs < 60:
            return 'just now'
        if secs < 3600:
            return f'{secs // 60} min ago'
        if secs < 86400:
            return f'{secs // 3600} h ago'
        if secs < 7 * 86400:
            return f'{secs // 86400} d ago'
        return value.strftime('%d %b %Y')

    app.jinja_env.filters['cat_icon'] = lambda c: CATEGORY_ICONS.get(c, 'fa-star')
    app.jinja_env.filters['status_color'] = lambda s: STATUS_COLORS.get(s, 'secondary')
