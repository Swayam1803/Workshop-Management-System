"""Notification history and read-state endpoints."""
from flask import Blueprint, g, jsonify, redirect, render_template, request, url_for

from models import notification as notification_model
from utils import login_required, to_oid

bp = Blueprint('notifications', __name__)
PER_PAGE = 20


@bp.route('/notifications')
@login_required
def index():
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except ValueError:
        page = 1
    total = notification_model.count_for_user(g.user['_id'])
    items = notification_model.list_for_user(g.user['_id'], limit=PER_PAGE, skip=(page - 1) * PER_PAGE)
    return render_template('notifications.html', items=items, page=page, pages=max((total + PER_PAGE - 1) // PER_PAGE, 1))


@bp.route('/notifications/<nid>/read', methods=['POST'])
@login_required
def mark_read(nid):
    oid = to_oid(nid)
    ok = bool(oid) and notification_model.mark_read(oid, g.user['_id'])
    if request.headers.get('X-Requested-With') == 'fetch':
        return jsonify(ok=ok, unread=notification_model.unread_count(g.user['_id']))
    return redirect(request.referrer or url_for('notifications.index'))


@bp.route('/notifications/read-all', methods=['POST'])
@login_required
def mark_all_read():
    notification_model.mark_all_read(g.user['_id'])
    if request.headers.get('X-Requested-With') == 'fetch':
        return jsonify(ok=True, unread=0)
    return redirect(request.referrer or url_for('notifications.index'))
