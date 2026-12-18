import os
import re
from datetime import datetime


OUTREACH_TEMPLATES = {
    "professional": "Hi {recruiter},\n\nI am excited about the {title} role at {company}. My background in {skills} aligns strongly with your needs.\n\nCould we schedule a brief conversation this week?\n\nBest,\n{name}",
    "concise": "Hi {recruiter}, I applied for {title} at {company}. I bring {skills}. Open to a quick call this week.\n- {name}",
    "friendly": "Hello {recruiter},\n\nHope your week is going well. I recently applied to {title} at {company} and would love to connect. I have hands-on experience with {skills}.\n\nCheers,\n{name}",
}


def validate_smtp_profile(host: str, user: str, password: str, port: int = 587) -> dict:
    if not host or "." not in host:
        return {"ok": False, "message": "SMTP host looks invalid"}
    if not user or "@" not in user:
        return {"ok": False, "message": "SMTP user email is required"}
    if not password or len(password) < 8:
        return {"ok": False, "message": "SMTP password/app password looks too short"}
    if int(port) <= 0:
        return {"ok": False, "message": "SMTP port must be positive"}
    return {"ok": True, "message": "SMTP profile validated"}


def detect_recruiter_email(company: str) -> tuple:
    normalized = re.sub(r"[^a-z0-9]+", "", (company or "").lower())
    domain = f"{normalized}.com" if normalized else "company.com"
    email = f"recruiting@{domain}"
    return domain, email


def build_outreach_from_template(template_name: str, context: dict) -> str:
    tpl = OUTREACH_TEMPLATES.get(template_name, OUTREACH_TEMPLATES["professional"])
    return tpl.format(**context)


def calendar_create_event(provider: str, title: str, start_iso: str, attendee_email: str) -> dict:
    # Adapter abstraction point for Google/Outlook calendar integrations.
    # For now we return a deterministic simulated event.
    event_id = f"{provider.lower()}-{abs(hash((title, start_iso, attendee_email))) % 9999999}"
    return {
        "provider": provider,
        "event_id": event_id,
        "title": title,
        "start_time": start_iso,
        "attendee": attendee_email,
        "status": "scheduled_simulated",
        "created_at": datetime.utcnow().isoformat() + "Z",
    }


def apply_smtp_env(host: str, user: str, password: str, port: int = 587):
    os.environ["SMTP_HOST"] = host
    os.environ["SMTP_USER"] = user
    os.environ["SMTP_PASS"] = password
    os.environ["SMTP_PORT"] = str(port)
