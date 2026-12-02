"""Ratings and reviews."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from models import feedback as feedback_model
from services import notification_service as ns
from routes.workshop_routes import get_workshop_or_404
from utils import clean, login_required, role_required

bp = Blueprint('feedback', __name__)


@bp.route('/workshops/<wid>/feedback', methods=['GET', 'POST'])
@login_required
def feedback(wid):
    w = get_workshop_or_404(wid)
    eligible, reason = (False, 'Only participant accounts can submit feedback.')
    if g.user['role'] == 'user':
        eligible, reason = feedback_model.is_eligible(g.user['_id'], w)
    existing = feedback_model.get(g.user['_id'], w['_id']) if g.user['role'] == 'user' else None
    if request.method == 'POST':
        if not eligible:
            abort(403, reason)
        try:
            rating = int(request.form.get('rating', 0))
        except ValueError:
            rating = 0
        review = clean(request.form.get('review'), 1500)
        if not 1 <= rating <= 5:
            flash('Please select a rating between 1 and 5 stars.', 'error')
        elif len(review) < 10:
            flash('Please write at least 10 characters of feedback.', 'error')
        else:
            created = feedback_model.submit(g.user['_id'], w['_id'], rating, review)
            if created:
                ns.notify_organizer(w, f'{g.user["name"]} rated "{w["title"]}" {rating}/5.', 'feedback')
            flash('Thank you! Your feedback was ' + ('submitted.' if created else 'updated.'), 'success')
            return redirect(url_for('feedback.feedback', wid=wid))
    dist = feedback_model.distribution([w['_id']])
    return render_template('feedback.html', w=w, eligible=eligible, reason=reason, existing=existing, dist=dist,
                           total=sum(dist.values()), reviews=feedback_model.list_for([w['_id']]))
