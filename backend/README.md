# AI-Assisted Civic Issue Management Platform - Backend

Community Based Mini Project (Semester 3).

An AI-assisted platform where citizens report civic problems (potholes, garbage, water leaks, broken
streetlights...). The system **detects duplicate complaints**, **prioritises issues transparently**,
**routes them to the right department**, and **requires photo evidence and citizen verification before a
complaint is closed**.

This repository contains the **backend API** (FastAPI). Frontend and ML modules are developed by teammates.

## Features
- **Authentication and roles**: citizen, officer, admin (JWT login)
- **Complaint intake**: title, description, location, severity, multiple photos
- **Auto-routing**: complaint goes to the matching department (Roads, Water Supply, Sanitation, ...)
- **Duplicate detection**: similar complaints nearby are linked to the original and add to its support
- **Transparent priority score (0-100)**: every factor (severity, community support, sensitive location,
  time open) is stored and returned, so users can see *why* a complaint ranks where it does
- **Evidence-based closure**: officer must upload photo proof, then the citizen (or admin) approves or
  rejects the fix. Rejected fixes reopen the complaint
- **Full status history** for every complaint
- **Admin analytics**: totals, department performance, top priorities, last 7 days

## Complaint lifecycle
```
submitted -> assigned -> in_progress -> resolved (photo proof) -> verified -> closed
                              ^                  |
                              |   (rejected)     v
                              +------------- reopened
```

## Tech stack
Python 3.10+, FastAPI, SQLAlchemy, SQLite (PostgreSQL supported), JWT (PyJWT), bcrypt.

## Project structure
```
app/
  main.py              app start, CORS, seeding (departments + admin)
  config.py            settings from environment / .env
  database.py          database connection
  models.py            all database tables
  schemas.py           request / response formats
  security.py          password hashing and JWT
  deps.py              login check and role check
  routers/
    auth.py            register, login, me, create staff
    complaints.py      create, list, detail, upvote
    workflow.py        officer status, evidence upload, verification
    admin.py           analytics, recalculate priorities
  services/
    ml.py              ML integration (category prediction + duplicate detection)
    priority.py        transparent priority engine
docs/API_GUIDE.md      endpoint guide for the frontend
uploads/               uploaded photos (not committed)
```

## Setup and run

**Windows (Command Prompt)**
```bat
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
python -m uvicorn app.main:app --reload
```

**macOS / Linux**
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000/docs** for interactive API documentation.

On first start the app creates the database tables, the default departments and one admin account
(taken from `ADMIN_EMAIL` / `ADMIN_PASSWORD` in `.env`). **Change these before any real use.**

## Demo accounts (created on first start)
| Role | Email | Password |
|---|---|---|
| Admin | value of `ADMIN_EMAIL` | value of `ADMIN_PASSWORD` |
| Officers (one per department) | `roads@example.com`, `water@example.com`, `sanitation@example.com`, `electricity@example.com`, `parks@example.com`, `other@example.com` | `Officer@123` |

Admins oversee (dashboard, create officers). Only the officers of a department work on its complaints, and only
the citizen who reported a problem can confirm the fix. Change these passwords before any real use.

## Quick demo flow (in /docs)
1. Register a citizen (`POST /auth/register`) and log in (**Authorize** button).
2. Report a problem (`POST /complaints`) - note the department, priority score and its factors.
3. Report a similar one at the same location - it is detected as a duplicate.
4. Log in as admin, create an officer (`POST /auth/staff`).
5. As officer: `PATCH /complaints/{id}/status` -> `in_progress`, then upload proof with
   `POST /complaints/{id}/evidence`.
6. As the citizen: `POST /complaints/{id}/verify` with `approved` (closes it) or `rejected` (reopens it).
7. As admin: `GET /admin/analytics`.

## ML integration
`app/services/ml.py` contains two functions the ML module plugs into:
- `predict_category(text) -> department name`
- `find_duplicate(db, text, lat, lng, category) -> (original_complaint or None, similarity 0..1)`

The current versions are simple rule-based placeholders (keywords and text overlap within 200 m). To use
the trained models, replace the body of these two functions; the rest of the backend does not change.

## AI features
See [docs/ML_INTEGRATION.md](docs/ML_INTEGRATION.md). Run `python evaluate_ml.py test_photos` to measure the AI.

## API guide
See [docs/API_GUIDE.md](docs/API_GUIDE.md).

## Team
- Backend: _<your name>_
- Frontend: _<name>_
- ML: _<name>_
