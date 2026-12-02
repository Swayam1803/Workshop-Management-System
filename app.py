"""Workshop Management System - application factory and entry point.

Run with:  python app.py
"""
import logging
import os
import threading
import time
from datetime import datetime

from flask import Flask, g, jsonify, render_template, request, session

import utils
from config import Config
from db import init_db
from models import notification as notification_model
from models import user as user_model
from models import workshop as workshop_model


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config['EXPORT_FOLDER'], exist_ok=True)
    init_db(app)
    utils.register_template_helpers(app)
    app.jinja_env.globals['csrf_token'] = utils.csrf_token  # visible inside imported macros too

    @app.before_request
    def load_user():
        g.user = None
        uid = session.get('user_id')
        if uid:
            user = user_model.get_user(uid)
            if user and user.get('account_status') == 'active':
                g.user = user
            else:
                session.clear()
        utils.check_csrf()

    @app.context_processor
    def inject_globals():
        ctx = {'csrf_token': utils.csrf_token, 'current_user': g.get('user'), 'CATEGORIES': workshop_model.CATEGORIES,
               'MODES': workshop_model.MODES, 'now': datetime.now()}
        user = g.get('user')
        if user:
            ctx['unread_count'] = notification_model.unread_count(user['_id'])
            ctx['recent_notifications'] = notification_model.list_for_user(user['_id'], limit=6)
        return ctx

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        resp.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        return resp

    from routes import (admin_routes, auth_routes, chatbot_routes, discussion_routes, feedback_routes,
                        notification_routes, organizer_routes, report_routes, user_routes, workshop_routes)
    for module in (auth_routes, user_routes, workshop_routes, organizer_routes, admin_routes, feedback_routes,
                   notification_routes, discussion_routes, report_routes, chatbot_routes):
        app.register_blueprint(module.bp)

    messages = {400: 'Bad request', 403: 'Access denied', 404: 'Page not found',
                413: 'The uploaded file is too large (maximum 4 MB).', 429: 'Too many requests', 500: 'Something went wrong'}

    def handle_error(err):
        code = getattr(err, 'code', 500) or 500
        text = getattr(err, 'description', None) if code in (400, 403, 404) else messages.get(code, 'Something went wrong')
        if code == 500:
            app.logger.exception('Unhandled error')
            text = messages[500]
        if request.path.startswith('/api/'):
            return jsonify(error=text), code
        return render_template('404.html', code=code, title=messages.get(code, 'Error'), message=text), code

    for code in messages:
        app.register_error_handler(code, handle_error)

    if app.config.get('SECRET_KEY_IS_GENERATED') and not app.config.get('TESTING'):
        app.logger.warning('SECRET_KEY is not set - using a temporary key. Sessions reset on restart.')
    return app


def start_reminder_scheduler(app, interval=900):
    """Background thread that sends workshop reminders every 15 minutes."""
    from services import notification_service

    def loop():
        time.sleep(20)
        while True:
            try:
                with app.app_context():
                    notification_service.send_due_reminders()
            except Exception:  # noqa: BLE001
                app.logger.exception('Reminder job failed')
            time.sleep(interval)

    threading.Thread(target=loop, daemon=True, name='reminders').start()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    application = create_app()
    debug = os.environ.get('FLASK_DEBUG', '0') == '1'
    if not debug or os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        start_reminder_scheduler(application)
    application.run(host='127.0.0.1', port=5000, debug=debug)
