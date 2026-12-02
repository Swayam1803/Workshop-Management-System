"""Per-workshop discussion threads."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from models import discussion as discussion_model
from routes.workshop_routes import get_workshop_or_404
from services import notification_service as ns
from utils import clean, login_required, to_oid

bp = Blueprint('discussions', __name__)


@bp.route('/workshops/<wid>/discussions', methods=['GET', 'POST'])
def discussions(wid):
    w = get_workshop_or_404(wid)
    if request.method == 'POST':
        if not g.user:
            flash('Please log in to join the discussion.', 'warning')
            return redirect(url_for('auth.login', next=request.path))
        message = clean(request.form.get('message'), 1000)
        parent = None
        if request.form.get('parent_id'):
            parent = discussion_model.get(to_oid(request.form['parent_id']))
            if not parent or parent['workshop_id'] != w['_id'] or parent['parent_id']:
                abort(400, 'Invalid discussion thread.')
        if len(message) < 2:
            flash('Please write a message.', 'error')
        else:
            discussion_model.add(w['_id'], g.user['_id'], message, parent['_id'] if parent else None)
            if parent and parent['user_id'] != g.user['_id']:
                ns.notify(parent['user_id'], f'{g.user["name"]} replied to your question in "{w["title"]}".',
                          'discussion_reply', w['_id'], email=False)
            if not parent and g.user['_id'] != w['organizer_id']:
                ns.notify_organizer(w, f'New question from {g.user["name"]} in "{w["title"]}".', 'discussion')
            flash('Reply posted.' if parent else 'Your question was posted.', 'success')
        return redirect(url_for('discussions.discussions', wid=wid) + '#threads')
    return render_template('discussions.html', w=w, threads=discussion_model.threads(w['_id']),
                           can_moderate=bool(g.user and (g.user['role'] == 'admin' or g.user['_id'] == w['organizer_id'])))


@bp.route('/discussions/<did>/delete', methods=['POST'])
@login_required
def delete(did):
    d = discussion_model.get(to_oid(did))
    if not d:
        abort(404)
    w = get_workshop_or_404(str(d['workshop_id']))
    if not (g.user['role'] == 'admin' or g.user['_id'] in (w['organizer_id'], d['user_id'])):
        abort(403, 'You cannot delete this message.')
    discussion_model.delete(d['_id'])
    flash('Message deleted.', 'success')
    return redirect(url_for('discussions.discussions', wid=w['_id']) + '#threads')
