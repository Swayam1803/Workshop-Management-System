# Workshop Management System

A full-stack web application for discovering, organising and attending workshops. Built with **Flask**, **MongoDB (PyMongo)**, Bootstrap 5, Chart.js and the Gemini API. Three roles (User, Organizer, Admin) each get their own dashboard and permissions.

## Features
- Session-based authentication, hashed passwords (Werkzeug), role-based authorization, CSRF protection, login rate-limiting
- Workshop CRUD with banners, modes (Online / Offline / Hybrid), capacity, deadlines; status (Upcoming / Ongoing / Completed / Cancelled) derived automatically from date and time, soonest first
- Registration with duplicate / deadline / capacity validation, **atomic seat counting (no overbooking)**, automatic **waiting list** with promotion and position tracking
- In-app notifications (bell dropdown, unread count, history page) + optional email; automatic 24-hour reminders
- Feedback and 1-5 star ratings (one editable review per participant), distribution and trend analytics (Chart.js)
- Advanced search and filters (name, instructor, category, date, mode, availability, status, sort by date or rating)
- Discussion section per workshop (questions, replies, moderation)
- Organizer dashboard, Admin dashboard (users, organizers, workshops, platform analytics)
- Reports as **PDF** (ReportLab), **Excel** (OpenPyXL) and **CSV**
- **AI Workshop Assistant** (Gemini) grounded in real MongoDB data, with a database-only fallback when the API is unavailable

## Technologies
Python 3.10+, Flask, PyMongo, python-dotenv, requests, ReportLab, OpenPyXL, HTML/CSS/JS, Bootstrap 5, Font Awesome, Chart.js (CDN assets need an internet connection).

## Folder structure
```
Workshop_Management_System/
├── app.py  config.py  db.py  utils.py  create_admin.py  seed_demo.py
├── requirements.txt  .env.example  .gitignore  README.md
├── models/      user, workshop, registration, feedback, notification, discussion
├── routes/      auth, user, organizer, admin, workshop, feedback, notification, discussion, report, chatbot
├── services/    email, notification, waitlist, report, chatbot
├── templates/   all HTML pages (+ _macros.html, _workshop_form.html)
├── static/      css/, js/, images/, uploads/ (user images, git-ignored)
├── exports/     generated files folder
└── tests/       test_app.py
```

## Installation (Windows 11, PowerShell)
```powershell
cd Workshop_Management_System
python -m venv venv
venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
copy .env.example .env
notepad .env                       # fill in values (see below)
```

## MongoDB configuration
**Local:** install *MongoDB Community Server* (https://www.mongodb.com/try/download/community) as a Windows service, then keep `MONGO_URI=mongodb://localhost:27017` in `.env`.
**Cloud (Atlas):** create a free cluster, add a database user and your IP to the access list, copy the connection string into `MONGO_URI`.
The database (`workshop_management` by default) and all indexes (unique email, unique registration per user and workshop, …) are created automatically on first start.

## Other configuration (`.env`)
| Key | Purpose |
|---|---|
| `SECRET_KEY` | Required for stable sessions. Generate: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `GEMINI_API_KEY` | Optional. Create a key at https://aistudio.google.com/apikey. Without it the assistant answers from the database only. |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | Optional SMTP login (Gmail: use an **App Password**, not your normal password). Without them only in-app notifications are used. |
| `MAIL_SERVER`, `MAIL_PORT` | Optional, default `smtp.gmail.com` / `587` |

## Create the first admin (secure)
Admins cannot be created through the website. Run:
```powershell
python create_admin.py
```
You will be asked for name, email and a hidden password. Organizers either apply at `/register/organizer` (an admin approves them under *Manage Organizers*) or are added directly by an admin.

Optional demo data: `python seed_demo.py` (creates demo organizer/participant, password `Demo12345`, and sample workshops).

## Run
```powershell
python app.py
```
Open **http://127.0.0.1:5000**. (Set `FLASK_DEBUG=1` for auto-reload while developing.)

## Run the tests
```powershell
python -m unittest discover -s tests -v
```
Tests use an in-memory MongoDB (mongomock), so no database server is needed.

## Troubleshooting
- **"Could not connect to MongoDB"** - start the *MongoDB* Windows service (`services.msc`) or check `MONGO_URI` / Atlas IP allow-list.
- **Charts or icons missing** - they load from CDNs; check your internet connection.
- **Logged out after every restart** - set a fixed `SECRET_KEY` in `.env`.
- **No emails** - check `MAIL_USERNAME` / App Password; failures are logged and never break the app.
- **Chatbot says it only uses database info** - `GEMINI_API_KEY` missing/invalid or the API is unreachable (fallback mode).
- **Image upload rejected** - only PNG/JPG/GIF/WEBP up to 4 MB.
- **PowerShell cannot activate venv** - run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Notes
- Workshop times are stored and compared in the server's local time zone.
- No admin approval workflow for workshops is included (organizer accounts are approved instead); admins can edit, cancel or delete any workshop.
- Reports use the built-in PDF font, which does not render non-Latin scripts (e.g. Devanagari); Excel/CSV exports do.
