import re

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.utils import timezone

from core.validators import NAME_RE

from .models import Application, CandidateProfile, Job
from .validators import validate_resume

User = get_user_model()
PHONE_RE = re.compile(r"^\+?[\d\s\-()]{7,20}$")


def clean_phone_value(value: str, required=True) -> str:
    value = " ".join((value or "").split())
    if not value:
        if required:
            raise forms.ValidationError("Please enter your phone number.")
        return ""
    if not PHONE_RE.match(value) or not 7 <= len(re.sub(r"\D", "", value)) <= 15:
        raise forms.ValidationError("Enter a valid phone number, e.g. +91 98765 43210.")
    return value


# --- Accounts ------------------------------------------------------------------------
class CandidateRegisterForm(forms.Form):
    full_name = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(label="Phone (optional)", required=False, max_length=20,
                            widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "placeholder": "+91 98765 43210"}))
    password1 = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="At least 10 characters. Avoid common passwords.")
    password2 = forms.CharField(label="Confirm password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    agree = forms.BooleanField(label="I agree that my details may be stored and shared with the employers I apply to.",
                               error_messages={"required": "Please accept this so we can process your applications."})

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if len(name) < 2 or not NAME_RE.match(name):
            raise forms.ValidationError("Please enter your name using letters only.")
        return name

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists. Try signing in instead.")
        return email

    def clean_phone(self):
        return clean_phone_value(self.cleaned_data.get("phone"), required=False)

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords don't match.")
        elif p1:
            probe = User(username=data.get("email", ""), email=data.get("email", ""), first_name=data.get("full_name", ""))
            try:
                password_validation.validate_password(p1, probe)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return data


class CandidateLoginForm(AuthenticationForm):
    username = forms.CharField(label="Email", max_length=254,
                               widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True, "inputmode": "email"}))
    error_messages = {
        "invalid_login": "That email and password don't match. Please try again.",
        "inactive": "This account is disabled. Please contact us.",
    }

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


# --- Applying -------------------------------------------------------------------------
class ApplyForm(forms.ModelForm):
    RESUME_CHOICES = [("saved", "Use my saved resume"), ("new", "Upload a new resume")]
    resume_choice = forms.ChoiceField(choices=RESUME_CHOICES, widget=forms.RadioSelect, required=False, initial="saved")
    resume_file = forms.FileField(label="Resume", required=False,
                                  help_text="PDF or Word (.pdf, .docx, .doc), up to 5 MB",
                                  widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.doc,.docx"}))
    save_to_profile = forms.BooleanField(required=False, initial=True, label="Save this as my default resume")
    consent = forms.BooleanField(label="I confirm the information I've given is accurate.",
                                 error_messages={"required": "Please confirm your details are accurate."})

    class Meta:
        model = Application
        fields = ["phone", "city", "experience_years", "notice_period_days", "expected_salary", "linkedin_url", "cover_letter"]
        labels = {"experience_years": "Total experience (years)", "notice_period_days": "Notice period (days)",
                  "expected_salary": "Expected salary (₹ lakh per year, optional)", "linkedin_url": "LinkedIn profile (optional)",
                  "cover_letter": "Why are you a good fit? (optional)", "city": "Current city"}
        widgets = {
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
            "city": forms.TextInput(attrs={"autocomplete": "address-level2", "placeholder": "e.g. Noida"}),
            "experience_years": forms.NumberInput(attrs={"step": "0.5", "min": 0, "max": 50}),
            "notice_period_days": forms.NumberInput(attrs={"min": 0, "max": 180}),
            "expected_salary": forms.NumberInput(attrs={"step": "0.5", "min": 0}),
            "linkedin_url": forms.URLInput(attrs={"placeholder": "https://www.linkedin.com/in/…"}),
            "cover_letter": forms.Textarea(attrs={"rows": 5, "maxlength": 3000}),
        }

    def __init__(self, *args, has_saved_resume=False, saved_resume_name="", **kwargs):
        super().__init__(*args, **kwargs)
        self.has_saved_resume = has_saved_resume
        if has_saved_resume:
            self.fields["resume_choice"].choices = [("saved", f"Use my saved resume ({saved_resume_name})"),
                                                    ("new", "Upload a new resume")]
        else:
            self.fields["resume_choice"].widget = forms.HiddenInput()
            self.fields["resume_choice"].initial = "new"

    def clean_phone(self):
        return clean_phone_value(self.cleaned_data.get("phone"))

    def clean_city(self):
        city = " ".join(self.cleaned_data["city"].split())
        if len(city) < 2:
            raise forms.ValidationError("Please enter your current city.")
        return city

    def clean_linkedin_url(self):
        url = self.cleaned_data.get("linkedin_url", "")
        if url and "linkedin.com" not in url.lower():
            raise forms.ValidationError("Please enter a LinkedIn profile link, or leave this blank.")
        return url

    def clean(self):
        data = super().clean()
        choice = data.get("resume_choice") or ("saved" if self.has_saved_resume else "new")
        f = data.get("resume_file")
        if choice == "new" or not self.has_saved_resume:
            if not f:
                self.add_error("resume_file", "Please upload your resume.")
            else:
                try:
                    validate_resume(f)
                except forms.ValidationError as exc:
                    self.add_error("resume_file", exc)
        else:
            data["resume_file"] = None
        data["resume_choice"] = choice
        return data


class ProfileForm(forms.ModelForm):
    full_name = forms.CharField(max_length=120)
    new_resume = forms.FileField(label="Replace default resume", required=False,
                                 help_text="PDF or Word, up to 5 MB", widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.doc,.docx"}))

    class Meta:
        model = CandidateProfile
        fields = ["phone", "city", "headline", "experience_years", "linkedin_url"]
        labels = {"experience_years": "Total experience (years)"}
        widgets = {"experience_years": forms.NumberInput(attrs={"step": "0.5", "min": 0, "max": 50}),
                   "phone": forms.TextInput(attrs={"type": "tel"})}

    clean_full_name = CandidateRegisterForm.clean_full_name

    def clean_phone(self):
        return clean_phone_value(self.cleaned_data.get("phone"), required=False)

    def clean_new_resume(self):
        f = self.cleaned_data.get("new_resume")
        if f:
            validate_resume(f)
        return f


# --- Staff -------------------------------------------------------------------------------
class JobForm(forms.ModelForm):
    skills_text = forms.CharField(label="Key skills", required=False, max_length=500,
                                  help_text="Comma-separated, e.g. Python, Django, REST APIs",
                                  widget=forms.TextInput(attrs={"placeholder": "Python, Django, REST APIs"}))

    class Meta:
        model = Job
        fields = ["title", "company", "category", "location", "work_mode", "employment_type", "shift", "experience_min",
                  "experience_max", "salary_min", "salary_max", "openings", "deadline", "summary", "description",
                  "requirements", "benefits", "status"]
        widgets = {
            "deadline": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "summary": forms.TextInput(attrs={"maxlength": 220}),
            "description": forms.Textarea(attrs={"rows": 7}),
            "requirements": forms.Textarea(attrs={"rows": 6}),
            "benefits": forms.Textarea(attrs={"rows": 4}),
            "salary_min": forms.NumberInput(attrs={"step": "0.5"}),
            "salary_max": forms.NumberInput(attrs={"step": "0.5"}),
        }
        labels = {"title": "Designation", "salary_min": "Salary from (₹ LPA)", "salary_max": "Salary to (₹ LPA)",
                  "experience_min": "Experience from (years)", "experience_max": "Experience to (years)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["skills_text"].initial = ", ".join(self.instance.skills or [])

    def clean_title(self):
        title = " ".join(self.cleaned_data["title"].split())
        if len(title) < 3:
            raise forms.ValidationError("Please enter a clear designation, e.g. “Python Full Stack Developer”.")
        return title

    def clean_company(self):
        company = " ".join(self.cleaned_data["company"].split())
        if len(company) < 2:
            raise forms.ValidationError("Please enter the company name.")
        return company

    def clean_location(self):
        location = " ".join(self.cleaned_data["location"].split())
        if len(location) < 2:
            raise forms.ValidationError("Please enter a city, or “Remote”.")
        return location

    def clean_skills_text(self):
        seen, skills = set(), []
        for s in self.cleaned_data.get("skills_text", "").split(","):
            s = " ".join(s.split())[:40]
            if s and s.lower() not in seen:
                seen.add(s.lower())
                skills.append(s)
        return skills[:20]

    def clean(self):
        data = super().clean()
        lo, hi = data.get("experience_min"), data.get("experience_max")
        if lo is not None and hi is not None and lo > hi:
            self.add_error("experience_max", "Must be the same as or more than the minimum.")
        smin, smax = data.get("salary_min"), data.get("salary_max")
        if smin is not None and smax is not None and smin > smax:
            self.add_error("salary_max", "Must be the same as or more than the minimum salary.")
        d = data.get("deadline")
        changed = "deadline" in self.changed_data or not self.instance.pk
        if d and changed and d < timezone.localdate():
            self.add_error("deadline", "The deadline can't be in the past.")
        if data.get("status") == Job.Status.PUBLISHED and d and d < timezone.localdate():
            self.add_error("deadline", "Move the deadline forward before publishing.")
        return data

    def save(self, commit=True):
        self.instance.skills = self.cleaned_data.get("skills_text", [])
        return super().save(commit)


class StatusForm(forms.Form):
    status = forms.ChoiceField(choices=Application.Status.choices)
    note = forms.CharField(required=False, max_length=1000, label="Message to the candidate (optional)",
                           widget=forms.Textarea(attrs={"rows": 3,
                                                        "placeholder": "e.g. Video interview on Monday 22 Dec at 11:00"}))
    notify = forms.BooleanField(required=False, initial=True, label="Email the candidate about this update")

    def __init__(self, *args, allowed=None, **kwargs):
        super().__init__(*args, **kwargs)
        if allowed is not None:
            self.fields["status"].choices = [(v, label) for v, label in Application.Status.choices if v in allowed]


class NotesForm(forms.Form):
    staff_notes = forms.CharField(required=False, max_length=5000, label="Internal notes",
                                  widget=forms.Textarea(attrs={"rows": 5, "placeholder": "Only admins can see this"}))
