"""Sample jobs, candidates and applications for demos. Salaries are illustrative."""
import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.utils import timezone

from .models import Application, ApplicationEvent, CandidateProfile, Job

User = get_user_model()
JOBS = [
    dict(title="Python Full Stack Developer", company="Nimbus Softworks", location="Bengaluru", category="it", work_mode="hybrid",
         experience_min=2, experience_max=5, salary_min=8, salary_max=16, openings=3,
         summary="Build and scale the web platform behind our SaaS products, from Django APIs to React screens.",
         description="- Design, build and maintain web applications across front end and back end\n"
                     "- Develop secure, well-documented REST APIs with Django and Django REST Framework\n"
                     "- Integrate payment gateways and third-party APIs\n"
                     "- Write clean, tested code and review your teammates' pull requests\n"
                     "- Deploy and monitor releases with Docker and CI/CD",
         requirements="- 2+ years building production web apps with Python and Django\n"
                      "- Comfortable with React, HTML5, CSS3 and modern JavaScript\n"
                      "- Strong SQL: schema design, indexing and query optimisation\n"
                      "- Git, pull-request workflows and automated testing",
         benefits="- Hybrid work: 3 days in the office\n- Health insurance for your family\n- Yearly learning budget",
         skills=["Python", "Django", "React", "REST APIs", "PostgreSQL", "Docker"]),
    dict(title="DevOps Engineer", company="Nimbus Softworks", location="Bengaluru", category="it", work_mode="hybrid",
         experience_min=3, experience_max=6, salary_min=12, salary_max=20,
         summary="Own our cloud infrastructure, CI/CD pipelines and production reliability.",
         description="- Run and improve our AWS infrastructure with Terraform\n- Maintain CI/CD pipelines and container platforms\n"
                     "- Set up monitoring, alerting and on-call runbooks",
         requirements="- 3+ years in DevOps or SRE roles\n- Hands-on with AWS, Docker, Kubernetes and Terraform\n- Scripting in Python or Bash",
         skills=["AWS", "Kubernetes", "Terraform", "Docker", "CI/CD"]),
    dict(title="Frontend Developer (React)", company="Pixel & Pine Studio", location="Remote", category="it", work_mode="remote",
         experience_min=1, experience_max=4, salary_min=6, salary_max=12,
         summary="Craft fast, accessible interfaces for our clients' web apps, working fully remotely.",
         description="- Build reusable React components with TypeScript\n- Turn Figma designs into pixel-accurate, responsive pages\n"
                     "- Improve performance and accessibility scores",
         requirements="- 1+ year of professional React experience\n- Strong CSS and responsive design\n- A portfolio or GitHub we can look at",
         skills=["React", "TypeScript", "CSS", "Accessibility"]),
    dict(title="Data Analyst", company="Riverstone Analytics", location="Hyderabad", category="data", work_mode="onsite",
         experience_min=1, experience_max=3, salary_min=5, salary_max=9, openings=2,
         summary="Turn business data into clear dashboards and recommendations for our retail clients.",
         description="- Write SQL to extract and clean data\n- Build dashboards in Power BI or Tableau\n- Present findings to client teams",
         requirements="- 1+ year in a data or BI role\n- Strong SQL and Excel\n- Python (pandas) is a plus",
         skills=["SQL", "Power BI", "Excel", "Python"]),
    dict(title="SEO Executive", company="Cedar Learning", location="Noida", category="marketing", work_mode="onsite",
         experience_min=1, experience_max=4, salary_min=3.5, salary_max=6,
         summary="Grow organic traffic and sign-ups for our online courses through technical and content SEO.",
         description="- Keyword research to find high-ranking, high-converting opportunities\n"
                     "- On-page SEO: titles, meta descriptions, headings, internal links and image alt text\n"
                     "- Technical audits: site speed, crawl errors, indexing, sitemaps and schema markup\n"
                     "- Report rankings and traffic in Google Analytics and Search Console",
         requirements="- 1+ year of hands-on SEO\n- Comfortable with Search Console, GA4 and Ahrefs or SEMrush\n- Clear written English",
         skills=["SEO", "Google Analytics", "Search Console", "Keyword research"]),
    dict(title="Digital Marketing Manager", company="Orbit Retail", location="Gurugram", category="marketing", work_mode="hybrid",
         experience_min=4, experience_max=8, salary_min=10, salary_max=15,
         summary="Lead paid, social and email marketing for a fast-growing online retail brand.",
         description="- Plan and manage monthly marketing budgets across channels\n- Lead a team of three marketers\n"
                     "- Report on cost per acquisition and revenue",
         requirements="- 4+ years in performance marketing, 1+ year managing people\n- Deep experience with Google Ads and Meta Ads",
         skills=["Google Ads", "Meta Ads", "Email marketing", "Team leadership"]),
    dict(title="Business Development Executive", company="Brightpath Fintech", location="Mumbai", category="sales", work_mode="onsite",
         experience_min=0, experience_max=3, salary_min=3, salary_max=6, openings=5,
         summary="Bring small businesses onto our payments platform and help them grow with it.",
         description="- Find and contact potential merchants\n- Run product demos and close deals\n- Keep the CRM up to date",
         requirements="- Excellent spoken English and Hindi\n- Freshers with strong communication are welcome\n- Own two-wheeler preferred",
         benefits="- Monthly incentives\n- Travel allowance", skills=["Sales", "Negotiation", "CRM"]),
    dict(title="Customer Support Associate", company="Kite Logistics", location="Delhi", category="support", work_mode="onsite",
         experience_min=0, experience_max=2, salary_min=2.6, salary_max=4, openings=10, shift="night",
         summary="Help our international customers track shipments and solve delivery issues by phone and chat.",
         description="- Answer customer calls, chats and emails\n- Resolve delivery issues with the operations team\n"
                     "- Log every case in the CRM",
         requirements="- Fluent spoken and written English\n- Comfortable with night shifts\n- Freshers welcome",
         benefits="- Night-shift allowance and cab facility\n- Free meals", skills=["Customer service", "English", "Chat support"]),
    dict(title="Operations Coordinator", company="Kite Logistics", location="Delhi", category="operations", work_mode="onsite",
         experience_min=1, experience_max=4, salary_min=3, salary_max=5, shift="rotational",
         summary="Keep shipments moving on time by coordinating warehouses, drivers and customers.",
         description="- Track daily shipments and fix delays\n- Coordinate with warehouse and delivery partners\n"
                     "- Prepare daily performance reports",
         requirements="- 1+ year in logistics or operations\n- Good with Excel and quick on the phone",
         skills=["Logistics", "Excel", "Coordination"]),
    dict(title="HR Recruiter", company="Nimbus Softworks", location="Bengaluru", category="hr", work_mode="onsite",
         experience_min=1, experience_max=3, salary_min=3, salary_max=5,
         summary="Find and hire great engineers and product people for our growing teams.",
         description="- Source candidates on job portals and LinkedIn\n- Screen, schedule interviews and close offers",
         requirements="- 1+ year of tech recruitment\n- Good communication and organisation", skills=["Recruitment", "Sourcing", "LinkedIn"]),
    dict(title="Accounts Executive", company="Greenleaf Healthcare", location="Pune", category="finance", work_mode="onsite",
         experience_min=2, experience_max=5, salary_min=3.5, salary_max=6,
         summary="Manage day-to-day accounting, vendor payments and GST filings for our clinic network.",
         description="- Record transactions and reconcile bank accounts\n- Process vendor payments\n- Prepare GST returns and support audits",
         requirements="- B.Com or M.Com with 2+ years of accounting\n- Tally and advanced Excel", skills=["Tally", "GST", "Excel"]),
    dict(title="UI/UX Design Intern", company="Pixel & Pine Studio", location="Remote", category="design", work_mode="remote",
         employment_type="INTERN", experience_min=0, experience_max=0, salary_min=None, salary_max=None,
         summary="Six-month remote internship designing web and mobile screens with our design team.",
         description="- Design screens in Figma\n- Run quick usability tests",
         requirements="- A portfolio (student projects count)\n- Basic Figma",
         skills=["Figma", "UI design"], status="draft"),
    dict(title="Graphic Designer", company="Orbit Retail", location="Gurugram", category="design", work_mode="onsite",
         experience_min=1, experience_max=3, salary_min=2.5, salary_max=4,
         summary="Create social posts, banners and email designs for our campaigns.",
         description="- Design social media creatives and ad banners\n- Keep our brand consistent",
         requirements="- 1+ year of design experience\n- Photoshop and Illustrator", skills=["Photoshop", "Illustrator"], status="closed"),
]


def make_pdf(lines: list[str]) -> bytes:
    """A small but valid one-page PDF (used as a sample resume)."""
    text = "BT /F1 12 Tf 72 760 Td 16 TL " + " ".join(
        f"({ln.replace('(', '[').replace(')', ']')}) Tj T*" for ln in lines) + " ET"
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


CANDIDATES = [
    ("Aditi Sharma", "aditi.sharma@example.com", "+91 98110 20304", "Noida", 3, "Python developer, 3 years in Django and React"),
    ("Rohit Verma", "rohit.verma@example.com", "+91 98990 11223", "Mumbai", 2, "Inside sales, B2B payments"),
    ("Sneha Kapoor", "sneha.kapoor@example.com", "+91 99530 44556", "Delhi", 1.5, "SEO executive"),
    ("Imran Khan", "imran.khan@example.com", "+91 97170 66778", "Bengaluru", 4, "Full stack engineer"),
    ("Neha Gupta", "neha.gupta@example.com", "+91 98731 88990", "Greater Noida", 0.5, "Fresher with strong communication"),
]


def seed_demo_data(staff=None):
    today = timezone.localdate()
    for i, spec in enumerate(JOBS):
        spec = dict(spec)
        status = spec.pop("status", "published")
        Job.objects.update_or_create(title=spec["title"], defaults={
            **spec, "status": status, "posted_by": staff,
            "deadline": None if i % 3 == 0 else today + timedelta(days=[0, 5, 21, 30, 45][i % 5] + (2 if i == 1 else 0)),
            "salary_min": Decimal(str(spec["salary_min"])) if spec.get("salary_min") is not None else None,
            "salary_max": Decimal(str(spec["salary_max"])) if spec.get("salary_max") is not None else None,
        })
    # stagger "posted" dates so the list looks lived-in
    for n, job in enumerate(Job.objects.filter(status__in=["published", "closed"]).order_by("pk")):
        Job.objects.filter(pk=job.pk).update(published_at=timezone.now() - timedelta(days=n * 2 + 1, hours=n))

    if Application.objects.exists():
        return
    rng = random.Random(5)
    jobs = {j.title: j for j in Job.objects.all()}
    plan = {
        "aditi.sharma@example.com": [("Python Full Stack Developer", "interview"), ("DevOps Engineer", "submitted")],
        "rohit.verma@example.com": [("Business Development Executive", "shortlisted"), ("Digital Marketing Manager", "rejected")],
        "sneha.kapoor@example.com": [("SEO Executive", "submitted"), ("Data Analyst", "submitted")],
        "imran.khan@example.com": [("Python Full Stack Developer", "submitted")],
        "neha.gupta@example.com": [("Customer Support Associate", "offered"),
                                   ("Business Development Executive", "submitted")],
    }
    path = {"shortlisted": ["shortlisted"], "interview": ["shortlisted", "interview"], "offered": ["shortlisted", "interview", "offered"],
            "rejected": ["rejected"], "submitted": []}
    for name, email, phone, city, exp, headline in CANDIDATES:
        user = User.objects.filter(username=email).first()
        if not user:
            first, _, last = name.partition(" ")
            user = User.objects.create_user(email, email, "Candidate@2026", first_name=first, last_name=last,
                                            role=User.Role.CANDIDATE)
        pdf = make_pdf([name, headline, f"{city} | {phone} | {email}", "", f"Experience: {exp} years",
                        "Sample resume generated for the demo."])
        fname = name.replace(" ", "_") + "_Resume.pdf"
        profile, _ = CandidateProfile.objects.get_or_create(user=user)
        profile.phone, profile.city, profile.headline, profile.experience_years = phone, city, headline, Decimal(str(exp))
        profile.resume.save(fname, ContentFile(pdf), save=False)
        profile.resume_name = fname
        profile.save()
        for title, final in plan[email]:
            created = timezone.now() - timedelta(days=rng.randint(1, 9), hours=rng.randint(0, 20))
            app = Application(job=jobs[title], candidate=user, full_name=name, email=email, phone=phone, city=city,
                              experience_years=Decimal(str(exp)), notice_period_days=rng.choice([0, 15, 30, 60]),
                              expected_salary=Decimal(str(round(rng.uniform(3, 10) * 2) / 2)), resume_name=fname,
                              cover_letter="I'd love to bring my experience to your team.", status=final)
            app.resume.save(fname, ContentFile(pdf), save=False)
            app.save()
            Application.objects.filter(pk=app.pk).update(created_at=created, status_changed_at=created)
            ev = ApplicationEvent.objects.create(application=app, to_status="submitted", actor=user, actor_label="Candidate",
                                                 note="Applied online", candidate_notified=True)
            ApplicationEvent.objects.filter(pk=ev.pk).update(created_at=created)
            prev, when = "submitted", created
            for step in path[final]:
                when += timedelta(hours=rng.randint(6, 40))
                note = {"interview": "Technical interview on Monday at 11:00 (video call).",
                        "rejected": "We need more team-leading experience for this role."}.get(step, "")
                ev = ApplicationEvent.objects.create(application=app, from_status=prev, to_status=step, actor=staff,
                                                     actor_label="Admin", note=note, candidate_notified=True)
                ApplicationEvent.objects.filter(pk=ev.pk).update(created_at=when)
                prev = step
