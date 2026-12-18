# JobPortal

A job portal website built with Django. Candidates register, search jobs by designation and apply with their resume. Admins post and remove job openings for different companies and review applicants through an interview pipeline.

**Stack:** Python 3.12 · Django 5 · Django REST Framework · PostgreSQL (SQLite for local dev) · Redis (optional cache) · Docker · Nginx · GitHub Actions
**Quality:** 93 automated tests · ruff lint · `manage.py check --deploy` clean · OpenAPI docs · works fully offline (self-hosted fonts, no CDNs)

![Open jobs](docs/screenshots/01-jobs.png)

## Requirements → features

| Requirement | What's built |
|---|---|
| **1. Candidate registration and login** | Sign up with name, email and password, then sign in with email. Uses Django's password rules (length, common and numeric passwords, similarity to name or email). Includes password reset by email (signed links that expire after 3 days), POST-only logout, and rate limits on sign-in, sign-up and reset. Admins use the same sign-in page and land on their dashboard |
| **2. Display available job openings** | The home page lists only published jobs whose deadline hasn't passed. Cards show company, location, work mode, experience, salary, category, skills, "Posted 3 days ago" and "Closes in N days". Each job page has responsibilities, requirements and benefits, plus Google for Jobs (`JobPosting`) structured data |
| **3. Search jobs by designation** | Results are ranked: exact title, then title starts with the text, then title contains it, then company, skill or summary matches. Live suggestions appear as you type (accessible, keyboard-friendly), with filters for category, location, work mode, job type and the candidate's experience |
| **4. Apply for jobs with resume upload** | Accepts PDF, DOCX or DOC up to 5 MB. Files are checked by **content**, not just extension, stored **privately** under random names, and downloadable only by the candidate and admins. Candidates can reuse their saved resume, and each application keeps its own copy. Includes one application per job, withdraw, and a progress tracker |
| **5. Admin can add and delete job openings** | The admin dashboard has add and edit forms (designation, company, category, location, experience and salary ranges, deadline, skills) with validation, plus publish/close. Delete goes through a confirmation page that says how many applications and resumes will be removed and offers **Close instead** |
| **6. Admin can view applicants** | Applicants can be viewed per job or across all jobs, with pipeline tabs and counts, search (name, email, phone, city, job, company), sort by experience or notice period, CSV export and resume download. Each applicant page has a status update (with an optional message emailed to the candidate), full history and internal notes |

| | |
|---|---|
| ![Live search](docs/screenshots/02-search.png) | ![Job details](docs/screenshots/03-job-detail.png) |
| ![Apply with resume](docs/screenshots/05-apply.png) | ![My applications](docs/screenshots/06-my-applications.png) |
| ![Admin dashboard](docs/screenshots/07-admin-dashboard.png) | ![Applicant](docs/screenshots/09-applicant.png) |

## Privacy and security
- **Resumes are private.** They are stored in `PRIVATE_MEDIA_ROOT`, outside every public folder, using a storage class with no URL at all. A permission-checked view serves them to the candidate or an admin only, and everyone else gets a 404, so the link doesn't even confirm an application exists. Responses use `attachment`, `nosniff`, `no-store` and a sandbox CSP.
- **Uploads are verified by their first bytes** (`%PDF-`, the Word OLE header, or a ZIP containing `word/document.xml`), so a renamed `.exe` is rejected. Size and type limits are enforced on the server and checked early in the browser.
- **Files are cleaned up.** Deleting a job or application removes its resume from disk after the database transaction commits.
- **One application per job** is enforced in the code under a row lock and by a database unique constraint.
- **Hiring pipeline rules:** only valid moves are allowed (for example, a candidate can't go straight from "submitted" to "hired"), and every change is recorded with who made it and when.
- **Accounts:**
  - Rate-limited sign-in, sign-up and password reset.
  - The same response for unknown emails and wrong passwords.
  - Open-redirect protection on `next=`.
  - Signed-in candidates can't reach admin pages.
- **Spreadsheet safety:** the CSV export escapes formula characters.
- **Text safety:** job text is HTML-escaped (bullet lines become lists safely).
- **Headers:** security headers on every response, and HSTS and secure cookies when `DEBUG=0`.

## Run it

```bash
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # admin, 13 sample jobs from 8 companies, 5 candidates with applications
python manage.py runserver          # http://localhost:8000
```

**Demo logins** (both sign in at `/login/`):
- **Admin:** `admin` / `Admin@JobPortal26`
- **Candidates:** `aditi.sharma@example.com`, `rohit.verma@example.com`, `sneha.kapoor@example.com`, `imran.khan@example.com`, `neha.gupta@example.com` / `Candidate@2026`

| URL | Page |
|---|---|
| `/` | Open jobs and search |
| `/jobs/<slug>/` | Job details and apply |
| `/register/` · `/login/` · `/password-reset/` | Accounts |
| `/my-applications/` · `/profile/` | Candidate area |
| `/manage/` | Admin dashboard: add, edit, close and delete job openings |
| `/manage/applicants/` | All applicants (filter by job, status, search) |
| `/admin/` | Django admin |
| `/api/v1/docs/` | OpenAPI / Swagger for the job search API |

Emails (application received, interview invitations, password reset) print to the terminal in development.

```bash
pytest            # 93 tests
ruff check .      # lint
cp .env.example .env && docker compose up --build    # Postgres + Gunicorn + Nginx at http://localhost
```

## Deploy (Render)
`render.yaml` is a Render Blueprint for one Python web service backed by Postgres. `DATABASE_SCHEMA` lets it share a Postgres server with another app: its tables live in their own schema.

- Static files are served by WhiteNoise, so no Nginx is needed.
- `RESUME_STORAGE=database` keeps resume files in Postgres, because the free web tier's disk is wiped on every restart. On a host with a persistent disk, leave it as `filesystem` and point `PRIVATE_MEDIA_ROOT` at the disk.
- `DJANGO_SECRET_KEY` and `DEMO_ADMIN_PASSWORD` are generated by Render and never stored in Git. The live admin password is in the service's Environment tab, not the documented local one.
- Each start runs `migrate` and `seed_demo --if-empty`, so sample data is added once and admin edits are never overwritten.

## Project layout
```
config/        settings (12-factor), URLs, security headers middleware
accounts/      custom User model (candidate / admin roles), email-or-username sign-in backend
jobs/          models, forms, services (business rules), views, admin, private storage, upload validation, seed data
core/          shared helpers: rate limiting, SEO meta and JSON-LD, name validation, robots.txt, health check
templates/     server-rendered pages and HTML/text emails
static/        CSS, self-hosted fonts, live-search script
tests/         93 pytest tests
deploy/        Nginx config
```
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for design decisions. Companies and jobs in the sample data are fictional.
