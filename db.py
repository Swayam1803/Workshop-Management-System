"""MongoDB connection and index creation."""
from flask import current_app
from pymongo import ASCENDING, DESCENDING, MongoClient


def init_db(app):
    if app.config.get('USE_MOCK_DB'):
        import mongomock
        client = mongomock.MongoClient()
    else:
        client = MongoClient(app.config['MONGO_URI'], serverSelectionTimeoutMS=5000)
        try:
            client.admin.command('ping')
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                'Could not connect to MongoDB. Make sure the MongoDB service is running and '
                f'MONGO_URI in your .env file is correct. Details: {exc}') from exc
    db = client[app.config['MONGO_DB_NAME']]
    app.extensions['mongo_db'] = db
    create_indexes(db)


def get_db():
    return current_app.extensions['mongo_db']


def create_indexes(db):
    db.users.create_index('email', unique=True)
    db.users.create_index('role')
    db.workshops.create_index([('start_dt', ASCENDING)])
    db.workshops.create_index('organizer_id')
    db.workshops.create_index('category')
    db.registrations.create_index([('user_id', ASCENDING), ('workshop_id', ASCENDING)], unique=True)  # no duplicates
    db.registrations.create_index([('workshop_id', ASCENDING), ('registration_status', ASCENDING)])
    db.feedback.create_index([('user_id', ASCENDING), ('workshop_id', ASCENDING)], unique=True)
    db.feedback.create_index('workshop_id')
    db.notifications.create_index([('recipient_id', ASCENDING), ('is_read', ASCENDING), ('created_at', DESCENDING)])
    db.discussions.create_index([('workshop_id', ASCENDING), ('created_at', ASCENDING)])
    db.discussions.create_index('parent_id')
