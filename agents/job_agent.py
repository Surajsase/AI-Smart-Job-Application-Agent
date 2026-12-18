"""
agents/job_agent.py
────────────────────
The "brain" of the application.

Uses LangChain's ReAct agent pattern with Claude (claude-sonnet-4-20250514)
as the LLM. The agent is given a set of tools that it can call in sequence
to fulfil the user's job-search goal:

  Tool 1 – search_jobs        : scrape live job listings
  Tool 2 – match_and_rank     : NLP match + rank
  Tool 3 – save_results       : persist to SQLite
  Tool 4 – compose_outreach   : draft recruiter emails
  Tool 5 – schedule_meeting   : simulate calendar booking

The agent decides on its own which tools to call and in what order
based on the user's prompt. This is the "agentic" part.
"""

import os
import json
from datetime import datetime, timedelta
from langgraph.prebuilt import create_react_agent
from langchain_core.prompts import PromptTemplate
from langchain_core.tools import tool
from langchain_anthropic import ChatAnthropic

from scrapers.job_scraper import fetch_jobs
from nlp.matcher import rank_jobs, skill_gap_summary
from database.db import insert_jobs, save_match, get_all_jobs, update_application_status, save_meeting, save_offer, save_match_feedback, get_feedback_weights


# ── Shared context passed into tools via closure ─────────────────────────────
# We use a simple module-level dict so tools can access user state.
_ctx: dict = {}


def set_context(user: dict) -> None:
    """Load the current user's profile into the agent context."""
    _ctx.update(user)


# ── Tool definitions ──────────────────────────────────────────────────────────

@tool
def search_jobs(query: str) -> str:
    """
    Search for job listings matching the user's role and location.
    Input: a search query string (role + optional location).
    Returns: summary of how many jobs were found and stored.
    """
    role     = _ctx.get("role", query)
    location = _ctx.get("location", "")
    max_per_source = int(_ctx.get("max_jobs_per_source", 20) or 20)
    sources_to_run = _ctx.get("sources_to_run")
    raw_jobs = fetch_jobs(role=role, location=location, max_per_source=max_per_source, sources_to_run=sources_to_run)

    if not raw_jobs:
        return "No jobs found from job boards. Try a broader role title."

    count = insert_jobs(raw_jobs)
    return (f"Found {len(raw_jobs)} jobs online. "
            f"Saved {count} new jobs to the database.")


@tool
def match_and_rank(dummy: str = "") -> str:
    """
    Match all stored jobs against the user's skill profile and rank them.
    Input: any string (ignored – context is loaded from user profile).
    Returns: JSON list of top 10 matched jobs with scores.
    """
    user_skills = _ctx.get("skills", [])
    user_exp    = _ctx.get("experience", 0)
    user_id     = _ctx.get("id")
    target_role = _ctx.get("role", "")

    all_jobs = get_all_jobs()
    if not all_jobs:
        return "No jobs in the database yet. Run search_jobs first."

    ranked = rank_jobs(
        user_skills,
        all_jobs,
        user_experience=user_exp,
        top_n=20,
        user_target_role=target_role,
        feedback_weights=get_feedback_weights(user_id) if user_id else {},
    )

    # Persist match scores
    for job in ranked:
        if user_id:
            save_match(
                user_id        = user_id,
                job_id         = job["id"],
                match_score    = job["score"],
                matched_skills = job.get("matched_skills", []),
                missing_skills = job.get("missing_skills", []),
            )

    # Return a concise summary for the agent
    summary = []
    for i, job in enumerate(ranked[:10], 1):
        summary.append({
            "rank"         : i,
            "title"        : job["title"],
            "company"      : job["company"],
            "score"        : f"{job['score']*100:.1f}%",
            "matched"      : job.get("matched_skills", []),
            "missing"      : job.get("missing_skills", []),
        })

    gap = skill_gap_summary(user_skills, ranked)
    return json.dumps({
        "top_matches": summary,
        "skill_gaps" : gap,
        "total_jobs_ranked": len(ranked),
    }, indent=2)


@tool
def compose_outreach(job_info: str) -> str:
    """
    Draft a professional email to a recruiter for a specific job, along with a LinkedIn connection message.
    Input: job title and company, e.g. "Senior Python Developer at Acme Corp"
    Returns: a ready-to-send email draft and linkedin message.
    """
    name  = _ctx.get("name", "Candidate")
    role  = _ctx.get("role", "Developer")
    exp   = _ctx.get("experience", 0)
    skills_str = ", ".join(_ctx.get("skills", [])[:8])
    linkedin = _ctx.get("linkedin_url", "")

    email_draft = f"""Subject: Application – {job_info}

Dear Hiring Team,

I hope this message finds you well. My name is {name}, and I am writing to
express my strong interest in the {job_info} position.

With {exp} year(s) of hands-on experience and expertise in {skills_str},
I am confident I can make an immediate positive impact on your team.

I would love the opportunity to speak with you about how my background
aligns with your needs. I am available for a call or video interview at
your earliest convenience — please see my availability below or suggest
a time that works for you.

{f'My LinkedIn profile: {linkedin}' if linkedin else ''}

Thank you for considering my application. I look forward to hearing from you.

Best regards,
{name}

[Availability slots auto-generated by AI Scheduler — see calendar invite]
"""
    linkedin_draft = f"""--- LINKEDIN CONNECTION MESSAGE ---
Hi Team, 
I'm {name}, a {role} with {exp} years of experience in {skills_str}.
I recently applied for the {job_info} role. I would love to connect and learn more about your team!
"""

    return email_draft + "\n" + linkedin_draft


@tool
def schedule_meeting(job_and_time: str) -> str:
    """
    Schedule a mock interview/meeting for a job application.
    Input: "job_id:<id> time:<YYYY-MM-DD HH:MM>" or a natural description.
    Returns: confirmation with meeting details.
    """
    # Parse job_id if provided, otherwise use a placeholder
    import re
    job_id_match = re.search(r"job_id:(\d+)", job_and_time)
    time_match   = re.search(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2})", job_and_time)

    meeting_time = time_match.group(1) if time_match else (
        (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d 10:00")
    )

    # In a real app we'd check user availability here
    availability = _ctx.get("availability", [])
    name = _ctx.get("name", "Candidate")

    # Simulate saving a meeting (app_id=1 as placeholder when called from agent)
    confirmation = {
        "status"         : "SCHEDULED ✓",
        "candidate"      : name,
        "meeting_time"   : meeting_time,
        "format"         : "Video call (Zoom / Google Meet)",
        "calendar_invite": f"Sent to {_ctx.get('email', 'candidate@email.com')}",
        "notes"          : "Please confirm 24 hours before the meeting.",
    }
    return json.dumps(confirmation, indent=2)


@tool
def shortlist_application(app_id: str) -> str:
    """Move an application into shortlisted status. Input: application id."""
    try:
        update_application_status(int(app_id), "shortlisted")
        return f"Application {app_id} moved to shortlisted."
    except Exception as e:
        return f"Failed to shortlist: {e}"


@tool
def log_offer(details: str) -> str:
    """Log offer details. Input format: app_id:<id>;base:<n>;bonus:<n>;currency:<USD>."""
    import re
    try:
        app_id = int(re.search(r"app_id:(\d+)", details).group(1))
        base_m = re.search(r"base:(\d+)", details)
        bonus_m = re.search(r"bonus:(\d+)", details)
        curr_m = re.search(r"currency:([A-Za-z]+)", details)
        save_offer(
            app_id,
            base_salary=float(base_m.group(1)) if base_m else None,
            bonus=float(bonus_m.group(1)) if bonus_m else None,
            currency=(curr_m.group(1).upper() if curr_m else "USD"),
            offer_notes=details,
            decision_status="open",
        )
        update_application_status(app_id, "offer")
        return f"Offer logged for application {app_id}."
    except Exception as e:
        return f"Could not log offer: {e}"


@tool
def vote_match(feedback: str) -> str:
    """Store match feedback. Input format: job_id:<id>;vote:up|down."""
    import re
    user_id = _ctx.get("id")
    if not user_id:
        return "No user id in context."
    try:
        job_id = int(re.search(r"job_id:(\d+)", feedback).group(1))
        vote_raw = re.search(r"vote:(up|down)", feedback, flags=re.I).group(1).lower()
        vote = 1 if vote_raw == "up" else -1
        save_match_feedback(user_id, job_id, vote)
        return f"Saved feedback for job {job_id}: {vote_raw}"
    except Exception as e:
        return f"Could not store feedback: {e}"


# ── Tools list ────────────────────────────────────────────────────────────────
TOOLS = [search_jobs, match_and_rank, compose_outreach, schedule_meeting, shortlist_application, log_offer, vote_match]


AGENT_PROMPT = """You are an expert AI Job Application Agent. Your goal is to help the user
find the best matching jobs, rank them, and optionally reach out to recruiters. Use your provided tools to accomplish these tasks."""


# ── Agent factory ─────────────────────────────────────────────────────────────

def build_agent():
    """
    Construct and return a LangGraph ReAct Agent.
    Called once per Streamlit session.
    """
    from utils.helpers import get_groq_or_fallback_llm
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY", "")

    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.3, max_tokens=2048, preferred_model="llama-3.3-70b-versatile")

    agent = create_react_agent(llm, tools=TOOLS, prompt=AGENT_PROMPT)
    return agent


def run_agent(user: dict, task: str = "search and rank jobs") -> str:
    """
    Main entry point called by the Streamlit app.
    Loads user context, builds agent, runs it, returns the final answer.
    """
    set_context(user)
    agent = build_agent()

    prompt = (
        f"The candidate's name is {user['name']}, role: {user['role']}, "
        f"location: {user['location']}, experience: {user['experience']} years, "
        f"skills: {', '.join(user['skills'][:12])}. "
        f"Task: {task}"
    )

    try:
        result = agent.invoke({"messages": [("user", prompt)]})
        return result["messages"][-1].content
    except Exception as e:
        return f"Agent error: {str(e)}"


def run_all_agents_workflow(user: dict, top_n: int = 10, max_jobs_per_source: int = 20) -> dict:
    """
    Deterministic multi-agent style execution that runs all agent capabilities:
    1) search_jobs
    2) match_and_rank
    3) compose_outreach (for top match)
    4) schedule_meeting (mock booking suggestion)
    """
    set_context({**user, "max_jobs_per_source": max_jobs_per_source})

    search_summary = search_jobs.invoke({"query": user.get("role", "jobs")})
    ranking_json = match_and_rank.invoke({"dummy": ""})

    outreach = ""
    schedule = ""
    top_job_label = ""
    try:
        parsed = json.loads(ranking_json)
        top_matches = parsed.get("top_matches", [])[:top_n]
        if top_matches:
            top = top_matches[0]
            top_job_label = f"{top.get('title','Role')} at {top.get('company','Company')}"
            outreach = compose_outreach.invoke({"job_info": top_job_label})
            schedule = schedule_meeting.invoke({"job_and_time": "job_id:1"})
    except Exception:
        pass

    return {
        "search_summary": search_summary,
        "ranking_json": ranking_json,
        "top_job_label": top_job_label,
        "outreach_draft": outreach,
        "schedule_confirmation": schedule,
    }
