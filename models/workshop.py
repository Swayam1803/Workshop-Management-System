"""Data access, validation and status logic for the `workshops` collection."""
import re
from datetime import datetime

from db import get_db
from utils import EMAIL_RE, clean, to_oid  # noqa: F401

CATEGORIES = ['Technology', 'Business', 'Design', 'Science', 'Arts & Creativity',
              'Health & Wellness', 'Personal Development', 'Career & Skills', 'Other']
MODES = ['Online', 'Offline', 'Hybrid']
STATUS_FILTERS = [('', 'Upcoming & ongoing'), ('upcoming', 'Upcoming'), ('ongoing', 'Ongoing'),
                  ('completed', 'Completed'), ('cancelled', 'Cancelled'), ('all', 'All workshops')]
PER_PAGE = 9


def _c():
    return get_db().workshops


# ------------------------------------------------------------------ status logic
def compute_status(w, now=None):
    """Status is derived from date/time; manual cancellation always wins."""
    now = now or datetime.now()
    if w.get('status') == 'cancelled':
        return 'cancelled'
    if now < w['start_dt']:
        return 'upcoming'
    if now < w['end_dt']:
        return 'ongoing'
    return 'completed'


def attach(w):
    """Add computed fields used by templates."""
    if w:
        w['display_status'] = compute_status(w)
        w['seats_available'] = max(w.get('seats_left', 0), 0)
        w['registered_count'] = w['max_capacity'] - w.get('seats_left', 0)
        w['is_full'] = w['seats_available'] == 0
    return w


def get_workshop(wid):
    oid = to_oid(wid) if isinstance(wid, str) else wid
    return attach(_c().find_one({'_id': oid})) if oid else None


def registration_blocker(w, now=None):
    """Return a human-readable reason why registration is not possible, or None."""
    now = now or datetime.now()
    status = compute_status(w, now)
    if status == 'cancelled':
        return 'This workshop has been cancelled.'
    if status == 'completed':
        return 'This workshop has already been completed.'
    if status == 'ongoing':
        return 'This workshop has already started.'
    if now > w['registration_deadline']:
        return 'The registration deadline has passed.'
    return None


# ------------------------------------------------------------------ validation
def validate_form(form, creating=True):
    """Validate workshop form data on the server. Returns (data, errors)."""
    d, errors = {}, []
    d['title'] = clean(form.get('title'), 120)
    d['description'] = clean(form.get('description'), 3000)
    d['category'] = clean(form.get('category'), 50)
    d['instructor'] = clean(form.get('instructor'), 100)
    d['mode'] = clean(form.get('mode'), 10)
    d['venue'] = clean(form.get('venue'), 200)
    d['meeting_link'] = clean(form.get('meeting_link'), 300)
    if len(d['title']) < 3:
        errors.append('Title must be at least 3 characters.')
    if len(d['description']) < 10:
        errors.append('Please provide a description (at least 10 characters).')
    if d['category'] not in CATEGORIES:
        errors.append('Please choose a valid category.')
    if len(d['instructor']) < 2:
        errors.append('Instructor name is required.')
    if d['mode'] not in MODES:
        errors.append('Please choose a valid workshop mode.')
    if d['mode'] != 'Online' and not d['venue']:
        errors.append('Venue is required for Offline and Hybrid workshops.')
    if d['mode'] == 'Online' and not d['venue']:
        d['venue'] = 'Online'
    if d['mode'] == 'Online' and not d['meeting_link']:
        errors.append('A meeting link is required for Online workshops.')
    if d['meeting_link'] and not re.match(r'^https?://\S+$', d['meeting_link'], re.I):
        errors.append('Meeting link must start with http:// or https://.')
    d['date'] = clean(form.get('date'), 10)
    d['start_time'] = clean(form.get('start_time'), 5)
    d['end_time'] = clean(form.get('end_time'), 5)
    try:
        d['start_dt'] = datetime.strptime(f"{d['date']} {d['start_time']}", '%Y-%m-%d %H:%M')
        d['end_dt'] = datetime.strptime(f"{d['date']} {d['end_time']}", '%Y-%m-%d %H:%M')
        if d['end_dt'] <= d['start_dt']:
            errors.append('End time must be after the start time.')
        if creating and d['start_dt'] <= datetime.now():
            errors.append('The workshop must be scheduled in the future.')
    except ValueError:
        errors.append('Please provide a valid date, start time and end time.')
    try:
        d['max_capacity'] = int(clean(form.get('max_capacity'), 6))
        if not 1 <= d['max_capacity'] <= 5000:
            raise ValueError
    except ValueError:
        d['max_capacity'] = 0
        errors.append('Capacity must be a whole number between 1 and 5000.')
    try:
        d['registration_deadline'] = datetime.strptime(clean(form.get('registration_deadline'), 16), '%Y-%m-%dT%H:%M')
        if 'start_dt' in d and d['registration_deadline'] > d['start_dt']:
            errors.append('The registration deadline must be on or before the workshop start.')
        if creating and d['registration_deadline'] <= datetime.now():
            errors.append('The registration deadline must be in the future.')
    except ValueError:
        errors.append('Please provide a valid registration deadline.')
    return d, errors


# ------------------------------------------------------------------ CRUD
def create_workshop(data, organizer_id, banner_image=None):
    doc = {
        'title': data['title'], 'description': data['description'], 'category': data['category'],
        'instructor': data['instructor'], 'organizer_id': organizer_id, 'date': data['date'],
        'start_time': data['start_time'], 'end_time': data['end_time'], 'start_dt': data['start_dt'],
        'end_dt': data['end_dt'], 'venue': data['venue'], 'mode': data['mode'],
        'meeting_link': data['meeting_link'], 'banner_image': banner_image,
        'max_capacity': data['max_capacity'], 'seats_left': data['max_capacity'],
        'registration_deadline': data['registration_deadline'], 'status': 'scheduled',
        'rating_avg': 0.0, 'rating_count': 0, 'reminder_sent': False, 'created_at': datetime.now(),
    }
    return _c().insert_one(doc).inserted_id


def update_workshop(w, data, banner_image=None):
    """Update a workshop. Capacity changes adjust remaining seats atomically."""
    delta = data['max_capacity'] - w['max_capacity']
    flt = {'_id': w['_id']}
    if delta < 0:
        flt['seats_left'] = {'$gte': -delta}  # cannot shrink below the number already registered
    fields = {k: data[k] for k in ('title', 'description', 'category', 'instructor', 'date', 'start_time',
                                   'end_time', 'start_dt', 'end_dt', 'venue', 'mode', 'meeting_link',
                                   'max_capacity', 'registration_deadline')}
    if banner_image:
        fields['banner_image'] = banner_image
    if data['start_dt'] != w['start_dt']:
        fields['reminder_sent'] = False
    return _c().update_one(flt, {'$set': fields, '$inc': {'seats_left': delta}}).matched_count == 1


def set_status(wid, status):
    _c().update_one({'_id': wid}, {'$set': {'status': status}})


def delete_workshop(wid):
    db = get_db()
    for name in ('registrations', 'feedback', 'discussions'):
        db[name].delete_many({'workshop_id': wid})
    db.notifications.delete_many({'related_workshop_id': wid})
    _c().delete_one({'_id': wid})


# ------------------------------------------------------------------ queries
def _status_query(status, now):
    live = {'status': {'$ne': 'cancelled'}}
    if status == 'upcoming':
        return {**live, 'start_dt': {'$gt': now}}
    if status == 'ongoing':
        return {**live, 'start_dt': {'$lte': now}, 'end_dt': {'$gt': now}}
    if status == 'completed':
        return {**live, 'end_dt': {'$lte': now}}
    if status == 'cancelled':
        return {'status': 'cancelled'}
    if status == 'all':
        return {}
    return {**live, 'end_dt': {'$gt': now}}  # default: upcoming + ongoing


def search(q='', category='', date='', mode='', availability='', status='', sort='date', page=1,
           per_page=PER_PAGE, organizer_id=None):
    """Search and filter workshops using real database records. Returns (items, total)."""
    now = datetime.now()
    query = {}
    q = clean(q, 100)
    if q:
        rx = {'$regex': re.escape(q), '$options': 'i'}
        query['$or'] = [{'title': rx}, {'instructor': rx}, {'category': rx}]
    if category:
        query['category'] = clean(category, 50)
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', date or ''):
        query['date'] = date
    if mode in MODES:
        query['mode'] = mode
    if availability == 'available':
        query['seats_left'] = {'$gt': 0}
    elif availability == 'full':
        query['seats_left'] = {'$lte': 0}
    if organizer_id:
        query['organizer_id'] = organizer_id
    query.update(_status_query(status, now))
    order = [('start_dt', 1)]
    if sort == 'rating':
        order = [('rating_avg', -1), ('rating_count', -1), ('start_dt', 1)]
    total = _c().count_documents(query)
    cursor = _c().find(query).sort(order).skip((max(page, 1) - 1) * per_page).limit(per_page)
    return [attach(w) for w in cursor], total


def list_by_organizer(org_id):
    return [attach(w) for w in _c().find({'organizer_id': org_id}).sort('start_dt', 1)]


def list_all(q='', status='all'):
    items, _ = search(q=q, status=status or 'all', per_page=1000)
    return items


def home_data():
    now = datetime.now()
    live = {'status': {'$ne': 'cancelled'}, 'start_dt': {'$gt': now}}
    upcoming = [attach(w) for w in _c().find(live).sort('start_dt', 1).limit(6)]
    featured = [attach(w) for w in _c().find(live).sort([('rating_avg', -1), ('rating_count', -1), ('start_dt', 1)]).limit(3)]
    cats = [(c, _c().count_documents({'category': c, 'status': {'$ne': 'cancelled'}, 'end_dt': {'$gt': now}}))
            for c in CATEGORIES]
    return upcoming, featured, cats
