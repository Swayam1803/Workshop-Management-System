"""Organizer (and admin) workshop management, participants and feedback analytics."""
from datetime import datetime

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from db import get_db
from models import feedback as feedback_model
from models import registration as registration_model
from models import workshop as workshop_model
from services import notification_service as ns
from services import waitlist_service
from utils import remove_upload, role_required, save_image, to_oid

bp = Blueprint('organizer', __name__, url_prefix='/organizer')


def owned_workshop_or_abort(wid):
    """Organizers may only manage their own workshops; admins may manage all."""
    w = workshop_model.get_workshop(wid)
    if not w:
        abort(404, 'Workshop not found.')
    if g.user['role'] != 'admin' and w['organizer_id'] != g.user['_id']:
        abort(403, 'You can only manage workshops that you own.')
    return w


def _form_values(w=None):
    if w is None:
        return {k: request.form.get(k, '') for k in ('title', 'description', 'category', 'instructor', 'date', 'start_time',
                                                    'end_time', 'venue', 'mode', 'meeting_link', 'max_capacity', 'registration_deadline')}
    return {'title': w['title'], 'description': w['description'], 'category': w['category'], 'instructor': w['instructor'],
            'date': w['date'], 'start_time': w['start_time'], 'end_time': w['end_time'], 'venue': w['venue'],
            'mode': w['mode'], 'meeting_link': w['meeting_link'], 'max_capacity': w['max_capacity'],
            'registration_deadline': w['registration_deadline'].strftime('%Y-%m-%dT%H:%M')}


@bp.route('/dashboard')
@role_required('organizer')
def dashboard():
    ws = workshop_model.list_by_organizer(g.user['_id'])
    ids = [w['_id'] for w in ws]
    by = lambda s: [w for w in ws if w['display_status'] == s]  # noqa: E731
    stats = {'total': len(ws), 'upcoming': len(by('upcoming')), 'completed': len(by('completed')),
             'registrations': registration_model.total_registered(ids),
             'participants': registration_model.distinct_participants(ids) if ids else 0,
             'rating': feedback_model.overall_average(ids)}
    live = [w for w in ws if w['display_status'] in ('upcoming', 'ongoing')]
    charts = {
        'reg': {'labels': [w['title'][:22] for w in ws[:10]],
                'datasets': [{'label': 'Registered', 'data': [w['registered_count'] for w in ws[:10]]},
                             {'label': 'Capacity', 'data': [w['max_capacity'] for w in ws[:10]]}]},
        'dist': {'labels': ['5★', '4★', '3★', '2★', '1★'],
                 'datasets': [{'label': 'Reviews', 'data': list(feedback_model.distribution(ids).values())}]},
    }
    return render_template('organizer_dashboard.html', stats=stats, upcoming=live[:6], charts=charts,
                           pending=g.user['account_status'] != 'active')


@bp.route('/workshops')
@role_required('organizer')
def workshops():
    return render_template('my_workshops.html', view='organizer', workshops=workshop_model.list_by_organizer(g.user['_id']))


@bp.route('/workshops/create', methods=['GET', 'POST'])
@role_required('organizer')
def create_workshop():
    if request.method == 'POST':
        data, errors = workshop_model.validate_form(request.form, creating=True)
        banner = None
        if not errors:
            try:
                banner = save_image(request.files.get('banner_image'), 'banners')
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            for e in errors:
                flash(e, 'error')
            return render_template('create_workshop.html', f=_form_values()), 400
        wid = workshop_model.create_workshop(data, g.user['_id'], banner)
        ns.announce_new_workshop(workshop_model.get_workshop(wid))
        flash('Workshop created and announced to participants.', 'success')
        return redirect(url_for('workshops.details', wid=wid))
    return render_template('create_workshop.html', f={'mode': 'Online', 'max_capacity': 30})


@bp.route('/workshops/<wid>/edit', methods=['GET', 'POST'])
@role_required('organizer', 'admin')
def edit_workshop(wid):
    w = owned_workshop_or_abort(wid)
    if request.method == 'POST':
        data, errors = workshop_model.validate_form(request.form, creating=False)
        banner = None
        if not errors:
            try:
                banner = save_image(request.files.get('banner_image'), 'banners')
            except ValueError as exc:
                errors.append(str(exc))
        if not errors and not workshop_model.update_workshop(w, data, banner):
            errors.append(f'Capacity cannot be lower than the {w["registered_count"]} participants already registered.')
        if errors:
            for e in errors:
                flash(e, 'error')
            return render_template('edit_workshop.html', w=w, f=_form_values()), 400
        if banner:
            remove_upload(w.get('banner_image'))
        if (data['start_dt'], data['end_dt'], data['venue'], data['mode']) != (w['start_dt'], w['end_dt'], w['venue'], w['mode']):
            ns.notify_many(ns.participants_of(w['_id'], include_waitlist=True),
                           f'Schedule update for "{data["title"]}": now {data["date"]}, {data["start_time"]}-{data["end_time"]} ({data["mode"]}).',
                           'workshop_update', w['_id'], email=True)
        waitlist_service.promote_waitlist(w['_id'])  # capacity may have increased
        flash('Workshop updated.', 'success')
        return redirect(url_for('workshops.details', wid=wid))
    return render_template('edit_workshop.html', w=w, f=_form_values(w))


@bp.route('/workshops/<wid>/cancel', methods=['POST'])
@role_required('organizer', 'admin')
def cancel_workshop(wid):
    w = owned_workshop_or_abort(wid)
    if w['display_status'] in ('completed', 'cancelled'):
        flash('This workshop can no longer be cancelled.', 'error')
    else:
        workshop_model.set_status(w['_id'], 'cancelled')
        ns.notify_many(ns.participants_of(w['_id'], include_waitlist=True),
                       f'"{w["title"]}" has been cancelled by the organizer.', 'workshop_cancelled', w['_id'], email=True)
        flash('Workshop cancelled and participants were notified.', 'success')
    return redirect(request.referrer or url_for('workshops.details', wid=wid))


@bp.route('/workshops/<wid>/delete', methods=['POST'])
@role_required('organizer', 'admin')
def delete_workshop(wid):
    w = owned_workshop_or_abort(wid)
    ns.notify_many(ns.participants_of(w['_id'], include_waitlist=True),
                   f'The workshop "{w["title"]}" was removed by the organizer.', 'workshop_cancelled', None, email=True)
    remove_upload(w.get('banner_image'))
    workshop_model.delete_workshop(w['_id'])
    flash('Workshop deleted.', 'success')
    return redirect(url_for('admin.workshops') if g.user['role'] == 'admin' else url_for('organizer.workshops'))


@bp.route('/registrations')
@role_required('organizer')
def registrations():
    ws = workshop_model.list_by_organizer(g.user['_id'])
    for w in ws:
        w['waitlisted'] = registration_model.count(w['_id'], 'waitlisted')
    return render_template('manage_registrations.html', workshops=ws, selected=None)


@bp.route('/workshops/<wid>/registrations')
@role_required('organizer', 'admin')
def workshop_registrations(wid):
    w = owned_workshop_or_abort(wid)
    return render_template('manage_registrations.html', workshops=None, selected=w,
                           participants=registration_model.for_workshop(w['_id']),
                           waitlist=registration_model.for_workshop(w['_id'], ('waitlisted',)),
                           cancelled=registration_model.for_workshop(w['_id'], ('cancelled',)))


@bp.route('/workshops/<wid>/attendance/<uid>', methods=['POST'])
@role_required('organizer', 'admin')
def attendance(wid, uid):
    w = owned_workshop_or_abort(wid)
    user_id = to_oid(uid)
    if w['display_status'] not in ('ongoing', 'completed'):
        flash('Attendance can be recorded once the workshop has started.', 'error')
    elif user_id:
        value = {'present': True, 'absent': False}.get(request.form.get('value'))
        get_db().registrations.update_one({'workshop_id': w['_id'], 'user_id': user_id, 'registration_status': 'registered'},
                                          {'$set': {'attended': value}})
        flash('Attendance saved.', 'success')
    return redirect(url_for('organizer.workshop_registrations', wid=wid))


@bp.route('/workshops/<wid>/remove/<uid>', methods=['POST'])
@role_required('organizer', 'admin')
def remove_participant(wid, uid):
    w = owned_workshop_or_abort(wid)
    user_id = to_oid(uid)
    res = waitlist_service.cancel_registration(user_id, w['_id'], by_organizer=True) if user_id else {'ok': False, 'message': 'Invalid user.'}
    flash('Participant removed.' if res['ok'] else res['message'], 'success' if res['ok'] else 'error')
    return redirect(url_for('organizer.workshop_registrations', wid=wid))


@bp.route('/analytics')
@role_required('organizer', 'admin')
def analytics():
    """Feedback analytics. Organizers see only their own workshops; admins see everything."""
    all_ws = workshop_model.list_by_organizer(g.user['_id']) if g.user['role'] == 'organizer' else workshop_model.list_all()
    selected = None
    if request.args.get('workshop_id'):
        selected = owned_workshop_or_abort(request.args['workshop_id'])
    scope = [selected] if selected else all_ws
    ids = [w['_id'] for w in scope]
    dist = feedback_model.distribution(ids)
    total = sum(dist.values())
    charts = {
        'dist': {'labels': ['5★', '4★', '3★', '2★', '1★'], 'datasets': [{'label': 'Reviews', 'data': list(dist.values())}]},
        'trend': {'labels': [t['label'] for t in feedback_model.trend(ids)],
                  'datasets': [{'label': 'Average rating', 'data': [t['avg'] for t in feedback_model.trend(ids)]}]},
        'per': {'labels': [w['title'][:22] for w in scope if w['rating_count']],
                'datasets': [{'label': 'Average rating', 'data': [w['rating_avg'] for w in scope if w['rating_count']]}]},
    }
    return render_template('feedback_analytics.html', all_workshops=all_ws, selected=selected, dist=dist, total=total,
                           average=feedback_model.overall_average(ids), charts=charts,
                           comments=feedback_model.list_for(ids, limit=30))
