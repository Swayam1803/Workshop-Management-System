"""Report data builders and PDF (ReportLab) / Excel (OpenPyXL) / CSV renderers."""
import csv
import io
from datetime import datetime
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from db import get_db
from models import registration as registration_model
from models import user as user_model
from models import workshop as workshop_model

REPORT_TYPES = {
    'workshops': 'Workshop details',
    'participants': 'Registered participant list',
    'registration_stats': 'Registration statistics',
    'attendance': 'Attendance / participation records',
    'feedback': 'Feedback and ratings',
    'waitlist': 'Waiting-list details',
}
FORMATS = {'pdf': 'application/pdf', 'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
           'csv': 'text/csv'}


def allowed_workshops(user):
    """Workshops this user may report on: all for admins, only own for organizers."""
    if user['role'] == 'admin':
        return workshop_model.list_all(status='all')
    return workshop_model.list_by_organizer(user['_id'])


def build_report(kind, user, workshop_id=None):
    """Returns (title, headers, rows). Raises PermissionError / KeyError for invalid requests."""
    if kind not in REPORT_TYPES:
        raise KeyError(kind)
    workshops = allowed_workshops(user)
    if workshop_id:
        workshops = [w for w in workshops if w['_id'] == workshop_id]
        if not workshops:
            raise PermissionError('You are not allowed to access this workshop report.')
    title = REPORT_TYPES[kind]
    rows = []
    if kind == 'workshops':
        headers = ['Title', 'Category', 'Instructor', 'Date', 'Time', 'Mode', 'Venue', 'Capacity', 'Registered',
                   'Available', 'Waitlisted', 'Status', 'Avg rating']
        for w in workshops:
            rows.append([w['title'], w['category'], w['instructor'], w['date'], f"{w['start_time']}-{w['end_time']}",
                         w['mode'], w['venue'], w['max_capacity'], w['registered_count'], w['seats_available'],
                         registration_model.count(w['_id'], 'waitlisted'), w['display_status'].title(),
                         w['rating_avg'] if w['rating_count'] else 'n/a'])
    elif kind == 'registration_stats':
        headers = ['Workshop', 'Date', 'Capacity', 'Registered', 'Waitlisted', 'Cancelled', 'Fill rate (%)']
        for w in workshops:
            rows.append([w['title'], w['date'], w['max_capacity'], w['registered_count'],
                         registration_model.count(w['_id'], 'waitlisted'), registration_model.count(w['_id'], 'cancelled'),
                         round(100 * w['registered_count'] / w['max_capacity'], 1)])
    elif kind == 'participants':
        headers = ['Workshop', 'Date', 'Participant', 'Email', 'Phone', 'Registered on']
        for w in workshops:
            for r in registration_model.for_workshop(w['_id']):
                rows.append([w['title'], w['date'], r['user']['name'], r['user']['email'], r['user'].get('phone') or '',
                             r['registration_date'].strftime('%Y-%m-%d %H:%M')])
    elif kind == 'attendance':
        headers = ['Workshop', 'Date', 'Participant', 'Email', 'Attendance']
        for w in workshops:
            for r in registration_model.for_workshop(w['_id']):
                att = {True: 'Attended', False: 'Absent'}.get(r.get('attended'), 'Not marked')
                rows.append([w['title'], w['date'], r['user']['name'], r['user']['email'], att])
    elif kind == 'waitlist':
        headers = ['Workshop', 'Date', 'Position', 'Participant', 'Email', 'Joined on']
        for w in workshops:
            for r in registration_model.for_workshop(w['_id'], ('waitlisted',)):
                rows.append([w['title'], w['date'], r.get('waiting_list_position'), r['user']['name'], r['user']['email'],
                             r['registration_date'].strftime('%Y-%m-%d %H:%M')])
    else:  # feedback
        headers = ['Workshop', 'Participant', 'Rating', 'Review', 'Submitted on']
        ids = [w['_id'] for w in workshops]
        for f in get_db().feedback.find({'workshop_id': {'$in': ids}}).sort('created_at', 1):
            u = user_model.get_user(f['user_id'])
            title_ = next(w['title'] for w in workshops if w['_id'] == f['workshop_id'])
            rows.append([title_, u['name'] if u else 'Former participant', f['rating'], f.get('review', ''),
                         f['created_at'].strftime('%Y-%m-%d %H:%M')])
    return title, headers, rows


# ------------------------------------------------------------------ renderers
def _safe(value):
    """Neutralise spreadsheet formula injection for text cells."""
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@'):
        return "'" + value
    return value


def render(fmt, title, headers, rows, user_name=''):
    stamp = datetime.now().strftime('%d %b %Y, %I:%M %p')
    if fmt == 'csv':
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([title]); w.writerow([f'Generated on {stamp}']); w.writerow([])
        w.writerow(headers)
        for r in rows:
            w.writerow([_safe(c) for c in r])
        return buf.getvalue().encode('utf-8-sig')
    if fmt == 'xlsx':
        wb = Workbook()
        ws = wb.active
        ws.title = ''.join(c for c in title if c not in '[]:*?/\\')[:31]
        ws['A1'] = title
        ws['A1'].font = Font(size=14, bold=True, color='1E1B4B')
        ws['A2'] = f'Generated on {stamp}'
        for c, h in enumerate(headers, 1):
            cell = ws.cell(row=4, column=c, value=h)
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='1E1B4B')
            cell.alignment = Alignment(horizontal='center')
        for r_i, r in enumerate(rows, 5):
            for c_i, v in enumerate(r, 1):
                ws.cell(row=r_i, column=c_i, value=_safe(v)).alignment = Alignment(wrap_text=True, vertical='top')
        for c in range(1, len(headers) + 1):
            longest = max([len(str(headers[c - 1]))] + [len(str(r[c - 1])) for r in rows] or [10])
            ws.column_dimensions[get_column_letter(c)].width = min(max(12, longest + 2), 50)
        ws.freeze_panes = 'A5'
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()
    # PDF
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=28, bottomMargin=28,
                            title=title)
    styles = getSampleStyleSheet()
    cell = ParagraphStyle('cell', parent=styles['BodyText'], fontSize=8, leading=10)
    head = ParagraphStyle('head', parent=cell, textColor=colors.white, fontName='Helvetica-Bold')
    story = [Paragraph(escape(title), styles['Title']),
             Paragraph(escape(f'Generated on {stamp}' + (f' by {user_name}' if user_name else '')), styles['Normal']),
             Spacer(1, 12)]
    if rows:
        data = [[Paragraph(escape(str(h)), head) for h in headers]]
        data += [[Paragraph(escape(str(c)), cell) for c in r] for r in rows]
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E1B4B')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F1F5F9')]),
            ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#CBD5E1')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
        story.append(table)
    else:
        story.append(Paragraph('No records found for this report.', styles['Normal']))
    doc.build(story)
    return out.getvalue()
