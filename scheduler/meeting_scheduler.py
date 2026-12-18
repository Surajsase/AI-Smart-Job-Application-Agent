"""
scheduler/meeting_scheduler.py
────────────────────────────────
Handles two advanced features:

  1. Recruiter outreach  – builds and "sends" email drafts
     (simulated: prints to console / saves to DB; no real SMTP needed
      unless SMTP env vars are set)

  2. Availability checker – compares user's free slots with proposed times

  3. Meeting scheduler   – picks the first available slot and confirms it

In production you'd integrate with Gmail API, Calendly, or Microsoft Graph.
Here we simulate the full flow so the UI shows realistic output.
"""

import os
import json
import smtplib
import random
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from database.db import save_meeting, update_application_status, get_meetings
from database.db import upsert_recruiter_contact
from utils.integrations import detect_recruiter_email, build_outreach_from_template, calendar_create_event


# ── Availability checker ──────────────────────────────────────────────────────

def check_availability(user_availability: list[str],
                       proposed_times: list[str]) -> list[str]:
    """
    Cross-check proposed meeting times against user's availability.
    Both lists contain ISO-format datetime strings.
    Returns the subset of proposed times that fall within user's availability.

    Simplified rule: a proposed time is 'available' if it's within ±2 hours
    of any slot in user_availability, or if user_availability is empty
    (treat as always available).
    """
    if not user_availability:
        return proposed_times   # no constraints → accept anything

    available: list[str] = []
    user_dts = []
    for s in user_availability:
        try:
            user_dts.append(datetime.fromisoformat(s))
        except ValueError:
            pass

    for proposed in proposed_times:
        try:
            prop_dt = datetime.fromisoformat(proposed)
        except ValueError:
            continue
        for u_dt in user_dts:
            diff = abs((prop_dt - u_dt).total_seconds()) / 3600
            if diff <= 2:
                available.append(proposed)
                break

    return available


def generate_meeting_slots(days_ahead: int = 5,
                           slots_per_day: int = 2) -> list[str]:
    """
    Generate a list of candidate meeting time slots starting from tomorrow.
    Used when the agent needs to propose times to a recruiter.
    """
    slots = []
    base = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
    hours_options = [10, 14]   # 10 AM and 2 PM

    for day in range(1, days_ahead + 1):
        day_dt = base + timedelta(days=day)
        if day_dt.weekday() >= 5:   # skip weekends
            continue
        for hour in hours_options[:slots_per_day]:
            slot = day_dt.replace(hour=hour)
            slots.append(slot.strftime("%Y-%m-%d %H:%M"))
    return slots


# ── Email builder ─────────────────────────────────────────────────────────────

def build_outreach_email(candidate: dict, job: dict,
                         available_slots: list[str],
                         template_name: str = "professional") -> dict:
    """
    Build a structured outreach email dict.
    Returns: { subject, body, to, from }
    """
    name     = candidate.get("name", "Candidate")
    skills   = ", ".join(candidate.get("skills", [])[:8])
    exp      = candidate.get("experience", 0)
    job_title= job.get("title", "the open position")
    company  = job.get("company", "your company")
    score    = job.get("match_score", 0)

    slots_str = "\n".join(f"  • {s}" for s in available_slots[:4])

    subject = f"Application for {job_title} – {name}"
    recruiter = job.get("recruiter_name", "Hiring Team")
    body_intro = build_outreach_from_template(template_name, {
        "recruiter": recruiter,
        "title": job_title,
        "company": company,
        "skills": skills,
        "name": name,
    })
    body = f"""{body_intro}

AI match score: {score*100:.0f}%
Experience: {exp} years

Available time slots:
{slots_str}

Email: {candidate.get('email', '')}
"""
    domain_guess, recruiter_email = detect_recruiter_email(company)
    if not job.get("recruiter_email"):
        job["recruiter_email"] = recruiter_email
    upsert_recruiter_contact(company, domain_guess, job["recruiter_email"], confidence=0.62, source="domain_heuristic")
    return {
        "subject": subject,
        "body"   : body,
        "to"     : job.get("recruiter_email"),
        "from"   : candidate.get("email", ""),
    }


# ── Email sender (real SMTP or simulation) ────────────────────────────────────

def send_email(email_dict: dict) -> dict:
    """
    Attempt to send the email via SMTP if credentials are configured.
    Falls back to simulation mode if not.
    Returns a result dict with status and message.
    """
    smtp_host = os.getenv("SMTP_HOST", "")
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_pass = os.getenv("SMTP_PASS", "")

    if smtp_host and smtp_user and smtp_pass:
        # ── Real SMTP send ────────────────────────────────────────────────
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = email_dict["subject"]
            msg["From"]    = smtp_user
            msg["To"]      = email_dict["to"]
            msg.attach(MIMEText(email_dict["body"], "plain"))

            with smtplib.SMTP(smtp_host, int(os.getenv("SMTP_PORT", 587))) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.sendmail(smtp_user, email_dict["to"], msg.as_string())

            return {"status": "sent", "message": f"Email sent to {email_dict['to']}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    else:
        # ── Simulation mode ───────────────────────────────────────────────
        sim_id = f"SIM-{random.randint(10000, 99999)}"
        return {
            "status" : "simulated",
            "message": (
                f"[SIMULATION] Email drafted (ID {sim_id}). "
                f"Would be sent to: {email_dict['to']}"
            ),
            "email_preview": email_dict,
        }


# ── Full outreach + scheduling workflow ──────────────────────────────────────

def run_outreach_and_schedule(user: dict,
                              job: dict,
                              app_id: int,
                              template_name: str = "professional",
                              calendar_provider: str = "google") -> dict:
    """
    End-to-end workflow for one job application:
      1. Check candidate availability
      2. Generate meeting slots
      3. Build outreach email
      4. Send / simulate email
      5. Pick first available slot → schedule meeting in DB
      6. Update application status to 'applied'

    Returns a summary dict shown in the Streamlit UI.
    """
    # Step 1 – candidate's available times
    user_slots = user.get("availability", [])
    proposed   = generate_meeting_slots(days_ahead=7, slots_per_day=2)
    confirmed  = check_availability(user_slots, proposed)

    # If no overlap, use all proposed (agent will negotiate)
    final_slots = confirmed if confirmed else proposed[:4]

    # Step 2 – build email
    email = build_outreach_email(
        candidate     = user,
        job           = job,
        available_slots = final_slots,
        template_name = template_name,
    )

    # Step 3 – send / simulate
    send_result = send_email(email)

    # Step 4 – schedule in DB
    meeting_time = final_slots[0] if final_slots else "TBD"
    meeting_id   = save_meeting(
        application_id  = app_id,
        meeting_time    = meeting_time,
        recruiter_email = email["to"],
        notes           = "Scheduled by AI agent",
    )

    # Step 5 – update status
    update_application_status(app_id, "scheduled")
    calendar_event = calendar_create_event(
        provider=calendar_provider,
        title=f"Interview - {job.get('title', 'Role')}",
        start_iso=meeting_time,
        attendee_email=email["to"],
    )

    return {
        "email_result" : send_result,
        "meeting_time" : meeting_time,
        "meeting_id"   : meeting_id,
        "slots_offered": final_slots[:4],
        "recruiter"    : email["to"],
        "subject"      : email["subject"],
        "email_body"   : email["body"],
        "calendar_event": calendar_event,
    }
