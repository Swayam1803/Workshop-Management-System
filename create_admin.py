"""Securely create (or promote) the first admin account from the command line.

Usage:  python create_admin.py
The password is typed in a hidden prompt and stored only as a hash.
"""
import getpass
import sys

from pymongo.errors import DuplicateKeyError

from app import create_app
from models import user as user_model
from utils import EMAIL_RE, clean, password_error


def main():
    app = create_app()
    with app.app_context():
        name = clean(input('Admin name: '), 80)
        email = clean(input('Admin email: '), 120).lower()
        if len(name) < 2 or not EMAIL_RE.match(email):
            sys.exit('A valid name and email are required.')
        password = getpass.getpass('Password (min 8 chars, letters + numbers): ')
        if password != getpass.getpass('Confirm password: '):
            sys.exit('Passwords do not match.')
        err = password_error(password)
        if err:
            sys.exit(err)
        try:
            user_model.create_user(name, email, password, role='admin')
        except DuplicateKeyError:
            sys.exit('An account with that email already exists.')
        print(f'Admin account created for {email}. You can now log in at /login.')


if __name__ == '__main__':
    main()
