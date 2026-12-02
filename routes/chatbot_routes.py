"""JSON endpoint for the floating AI Workshop Assistant."""
from flask import Blueprint, jsonify, request

from services import chatbot_service
from utils import clean

bp = Blueprint('chatbot', __name__)


@bp.route('/api/chatbot', methods=['POST'])
def chat():
    payload = request.get_json(silent=True) or {}
    message = clean(payload.get('message'), 500)
    if not message:
        return jsonify(reply='Please type a question about our workshops.', source='system'), 400
    history = payload.get('history') if isinstance(payload.get('history'), list) else []
    history = [{'role': clean(h.get('role'), 4), 'text': clean(h.get('text'), 600)} for h in history[-6:] if isinstance(h, dict)]
    try:
        return jsonify(chatbot_service.ask(message, history))
    except Exception:  # noqa: BLE001 - never expose internals to the browser
        return jsonify(reply='Sorry, the assistant is unavailable right now. Please try again shortly.', source='error'), 200
