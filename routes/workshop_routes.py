"""Public pages: home, workshop discovery, details, registration and cancellation."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from db import get_db
from models import discussion as discussion_model
from models import feedback as feedback_model
from models import registration as registration_model
from models import user as user_model
from models import workshop as workshop_model
from services import waitlist_service
from utils import login_required, role_required, to_oid

bp = Blueprint('workshops', __name__)


def get_workshop_or_404(wid):
    w = workshop_model.get_workshop(wid)
    if not w:
        abort(404, 'Workshop not found.')
    return w


@bp.route('/')
def index():
    upcoming, featured, cats = workshop_model.home_data()
    db = get_db()
    stats = {'workshops': db.workshops.count_documents({}), 'participants': user_model.count('user'),
             'registrations': registration_model.total_registered(), 'organizers': user_model.count('organizer', 'active')}
    return render_template('index.html', upcoming=upcoming, featured=featured, categories=cats, stats=stats,
                           testimonials=feedback_model.testimonials())


@bp.route('/workshops')
def explore():
    f = {k: request.args.get(k, '') for k in ('q', 'category', 'date', 'mode', 'availability', 'status', 'sort')}
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except ValueError:
        page = 1
    items, total = workshop_model.search(page=page, **f)
    pages = max((total + workshop_model.PER_PAGE - 1) // workshop_model.PER_PAGE, 1)
    args = {k: v for k, v in request.args.items() if k != 'page'}
    return render_template('workshops.html', workshops=items, total=total, page=page, pages=pages, f=f,
                           status_filters=workshop_model.STATUS_FILTERS, args=args)


@bp.route('/workshops/<wid>')
def details(wid):
    w = get_workshop_or_404(wid)
    reg = registration_model.get(g.user['_id'], w['_id']) if g.user else None
    is_manager = bool(g.user and (g.user['role'] == 'admin' or g.user['_id'] == w['organizer_id']))
    can_see_link = is_manager or bool(reg and reg['registration_status'] == 'registered')
    dist = feedback_model.distribution([w['_id']])
    return render_template(
        'workshop_details.html', w=w, reg=reg, blocker=workshop_model.registration_blocker(w),
        organizer=user_model.get_user(w['organizer_id']), is_manager=is_manager, can_see_link=can_see_link,
        dist=dist, reviews=feedback_model.list_for([w['_id']], limit=3),
        discussion_count=discussion_model.count(w['_id']), waitlisted=registration_model.count(w['_id'], 'waitlisted'))


@bp.route('/workshops/<wid>/register', methods=['POST'])
@role_required('user')
def register(wid):
    w = get_workshop_or_404(wid)
    res = waitlist_service.register_user(g.user['_id'], w['_id'])
    flash(res['message'], 'success' if res['ok'] and res['status'] == 'registered' else ('warning' if res['ok'] else 'error'))
    return redirect(url_for('workshops.details', wid=wid))


@bp.route('/workshops/<wid>/cancel-registration', methods=['POST'])
@role_required('user')
def cancel_registration(wid):
    w = get_workshop_or_404(wid)
    res = waitlist_service.cancel_registration(g.user['_id'], w['_id'])
    flash(res['message'], 'success' if res['ok'] else 'error')
    return redirect(request.form.get('next') if (request.form.get('next') or '').startswith('/') and not (request.form.get('next') or '').startswith('//')
                    else url_for('workshops.details', wid=wid))
