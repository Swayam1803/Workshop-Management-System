"""Dashboard redirect, profile management and the participant's workshops."""
from datetime import datetime

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from models import notification as notification_model
from models import registration as registration_model
from models import user as user_model
from models import workshop as workshop_model
from utils import PHONE_RE, clean, login_required, password_error, remove_upload, role_required, save_image

bp = Blueprint('user', __name__)


@bp.route('/dashboard')
@login_required
def dashboard():
    role = g.user['role']
    if role == 'admin':
        return redirect(url_for('admin.dashboard'))
    if role == 'organizer':
        return redirect(url_for('organizer.dashboard'))
    regs = registration_model.for_user(g.user['_id'])
    upcoming = [r for r in regs if r['registration_status'] == 'registered' and r['workshop']['display_status'] in ('upcoming', 'ongoing')]
    waiting = [r for r in regs if r['registration_status'] == 'waitlisted' and r['workshop']['display_status'] == 'upcoming']
    done = [r for r in regs if r['registration_status'] == 'registered' and r['workshop']['display_status'] == 'completed']
    mine = {r['workshop_id'] for r in regs if r['registration_status'] in ('registered', 'waitlisted')}
    suggestions, _ = workshop_model.search(status='upcoming', per_page=12)
    suggestions = [w for w in suggestions if w['_id'] not in mine][:3]
    return render_template('user_dashboard.html', upcoming=upcoming, waiting=waiting, completed=done,
                           suggestions=suggestions, unread=notification_model.unread_count(g.user['_id']))


@bp.route('/my-workshops')
@role_required('user')
def my_workshops():
    regs = registration_model.for_user(g.user['_id'])
    groups = {
        'upcoming': [r for r in regs if r['registration_status'] == 'registered' and r['workshop']['display_status'] in ('upcoming', 'ongoing')],
        'waitlisted': [r for r in regs if r['registration_status'] == 'waitlisted' and r['workshop']['display_status'] == 'upcoming'],
        'history': [r for r in regs if r['registration_status'] == 'registered' and r['workshop']['display_status'] in ('completed', 'cancelled')],
        'cancelled': [r for r in regs if r['registration_status'] == 'cancelled'],
    }
    return render_template('my_workshops.html', view='user', groups=groups)


@bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'password':
            current, new = request.form.get('current_password', ''), request.form.get('new_password', '')
            if not user_model.verify_password(g.user, current):
                flash('Your current password is incorrect.', 'error')
            elif password_error(new):
                flash(password_error(new), 'error')
            elif new != request.form.get('confirm_password', ''):
                flash('New passwords do not match.', 'error')
            else:
                user_model.set_password(g.user['_id'], new)
                flash('Password updated successfully.', 'success')
        else:
            name, phone = clean(request.form.get('name'), 80), clean(request.form.get('phone'), 20)
            if len(name) < 2:
                flash('Please enter your name.', 'error')
            elif phone and not PHONE_RE.match(phone):
                flash('Phone number may only contain digits, spaces, + - ( ).', 'error')
            else:
                fields = {'name': name, 'phone': phone}
                try:
                    image = save_image(request.files.get('profile_image'), 'profiles')
                    if image:
                        remove_upload(g.user.get('profile_image'))
                        fields['profile_image'] = image
                    user_model.update_user(g.user['_id'], fields)
                    flash('Profile updated.', 'success')
                except ValueError as exc:
                    flash(str(exc), 'error')
        return redirect(url_for('user.profile'))
    return render_template('profile.html')
