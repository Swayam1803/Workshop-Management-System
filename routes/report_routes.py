"""Report generation (PDF / Excel / CSV) for organizers and admins."""
from flask import Blueprint, Response, abort, g, render_template, request

from services import report_service
from utils import clean, role_required, to_oid

bp = Blueprint('reports', __name__)


@bp.route('/reports')
@role_required('organizer', 'admin')
def index():
    return render_template('reports.html', types=report_service.REPORT_TYPES,
                           workshops=report_service.allowed_workshops(g.user))


@bp.route('/reports/download')
@role_required('organizer', 'admin')
def download():
    kind, fmt = clean(request.args.get('type'), 30), clean(request.args.get('format'), 5)
    if kind not in report_service.REPORT_TYPES or fmt not in report_service.FORMATS:
        abort(400, 'Unknown report type or format.')
    wid = None
    if request.args.get('workshop_id'):
        wid = to_oid(request.args['workshop_id'])
        if not wid:
            abort(400, 'Invalid workshop.')
    try:
        title, headers, rows = report_service.build_report(kind, g.user, wid)
    except PermissionError as exc:
        abort(403, str(exc))
    data = report_service.render(fmt, title, headers, rows, g.user['name'])
    return Response(data, mimetype=report_service.FORMATS[fmt],
                    headers={'Content-Disposition': f'attachment; filename={kind}_report.{fmt}'})
