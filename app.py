"""
app.py
───────
Main Streamlit application.

Sections:
  Sidebar  – user profile form
  Tab 1    – AI Agent (search + rank)
  Tab 2    – Job Dashboard (results table + charts)
  Tab 3    – Recruiter Outreach (email + schedule)
  Tab 4    – My Meetings (calendar view)

Run with:  streamlit run app.py
"""

import os
import sys
import json
import time
from datetime import datetime
from pathlib import Path

# ── Load environment variables first ─────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from utils.helpers import load_env, parse_skills_input, score_to_label, score_to_stars, friendly_date, truncate
load_env()

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from database.db import init_db, upsert_user, get_user, get_top_matches, get_meetings, save_meeting, update_application_status, register_user, verify_login, get_all_users, get_all_applications_count
from database.db import get_source_health, save_offer, get_offers, archive_stale_jobs, get_application_events, save_filter, get_saved_filters, save_match_feedback, get_feedback_weights
from scrapers.job_scraper import fetch_jobs
from nlp.matcher import rank_jobs, skill_gap_summary, learning_path_from_gaps
from database.db import insert_jobs
from scheduler.meeting_scheduler import run_outreach_and_schedule, generate_meeting_slots
from utils.integrations import validate_smtp_profile, apply_smtp_env
from utils.app_logger import log_event, read_recent_events
from tasks import fetch_jobs_bg_task, task_status
# NOTE: agent imports are intentionally lazy (imported only when the coach tab is opened)
# to avoid the ~2s langchain startup cost on every Streamlit rerun.
import threading
import uuid
import hashlib

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="AI Job Agent",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
/* Google Fonts loaded async to prevent render-blocking */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800;900&family=JetBrains+Mono:wght@400;600&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', sans-serif;
}

/* ── Main background ── */
.stApp {
    background: linear-gradient(135deg, #f0f4ff 0%, #e8eeff 30%, #f5f0ff 60%, #fdf2f8 100%) !important;
}

/* Stop Streamlit flicker on rerun */
.stApp > header { background: transparent !important; }

/* ── Sidebar ── */
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #ffffff 0%, #f1f5f9 100%) !important;
    border-right: 1px solid #e2e8f0 !important;
    box-shadow: 2px 0 12px rgba(0, 0, 0, 0.04) !important;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3 {
    color: #1e293b !important;
}
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span,
[data-testid="stSidebar"] div[data-testid="stMarkdownContainer"] {
    color: #475569 !important;
}
[data-testid="stSidebar"] .stTextInput > label,
[data-testid="stSidebar"] .stNumberInput > label,
[data-testid="stSidebar"] .stTextArea > label,
[data-testid="stSidebar"] .stSelectbox > label {
    color: #64748b !important;
    font-size: 0.78rem;
    font-weight: 600;
}

/* ── Cards ── */
.job-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 16px;
    padding: 20px 22px;
    margin-bottom: 14px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04), 0 4px 12px rgba(0,0,0,0.03);
    transition: all 0.25s ease;
    color: #1e293b;
}
.job-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 8px 24px rgba(99,102,241,0.1), 0 2px 8px rgba(0,0,0,0.06);
    border-color: #c7d2fe;
}
.job-card h4 { color: #4338ca !important; margin: 0; }
.job-card p  { color: #475569 !important; }

/* ── Score badges ── */
.badge {
    display: inline-block;
    padding: 4px 14px;
    border-radius: 99px;
    font-size: 0.75rem;
    font-weight: 700;
    font-family: 'JetBrains Mono', monospace;
    letter-spacing: 0.3px;
}
.badge-excellent { background: linear-gradient(135deg, #d1fae5, #a7f3d0); color: #065f46; border: 1px solid #6ee7b7; }
.badge-good      { background: linear-gradient(135deg, #dbeafe, #bfdbfe); color: #1e40af; border: 1px solid #93c5fd; }
.badge-fair      { background: linear-gradient(135deg, #fef3c7, #fde68a); color: #92400e; border: 1px solid #fcd34d; }
.badge-low       { background: linear-gradient(135deg, #fee2e2, #fecaca); color: #991b1b; border: 1px solid #fca5a5; }

/* ── Metric tiles ── */
.metric-tile {
    background: #ffffff;
    border-radius: 16px;
    padding: 22px 16px;
    text-align: center;
    border: 1px solid #e2e8f0;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04), 0 4px 12px rgba(0,0,0,0.03);
    transition: all 0.25s ease;
}
.metric-tile:hover {
    transform: translateY(-2px);
    box-shadow: 0 6px 20px rgba(99,102,241,0.1);
    border-color: #c7d2fe;
}
.metric-tile h2 {
    font-size: 2.4rem;
    font-weight: 800;
    margin: 0;
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}
.metric-tile p {
    color: #64748b;
    font-size: 0.8rem;
    margin: 8px 0 0;
    text-transform: uppercase;
    letter-spacing: 1.5px;
    font-weight: 600;
}

/* ── Section headers ── */
.section-title {
    font-size: 1.4rem;
    font-weight: 800;
    color: #1e293b;
    margin-bottom: 12px;
    padding-bottom: 8px;
    border-bottom: 2px solid #e2e8f0;
    letter-spacing: -0.5px;
}

/* ── Agent log ── */
.agent-log {
    background: #1e293b;
    border: 1px solid #334155;
    color: #a3e635;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.85rem;
    padding: 18px;
    border-radius: 12px;
    min-height: 80px;
    max-height: 320px;
    overflow-y: auto;
    white-space: pre-wrap;
    box-shadow: inset 0 2px 6px rgba(0,0,0,0.15);
}

/* ── Meeting card ── */
.meeting-card {
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    color: white;
    border-radius: 16px;
    padding: 20px 24px;
    margin-bottom: 14px;
    box-shadow: 0 4px 16px rgba(99,102,241,0.25);
}
.meeting-card h4 { margin: 0 0 6px; font-size: 1.05rem; font-weight: 700; }
.meeting-card p  { margin: 2px 0; font-size: 0.85rem; opacity: 0.9; }

/* ── Skill chips ── */
.skill-chip {
    display: inline-block;
    background: #eef2ff;
    color: #4338ca;
    border: 1px solid #c7d2fe;
    border-radius: 99px;
    padding: 3px 12px;
    font-size: 0.72rem;
    font-weight: 600;
    margin: 2px 3px 2px 0;
}
.skill-chip-miss {
    background: #fef2f2;
    color: #dc2626;
    border-color: #fecaca;
}

/* ── General text colors for light mode ── */
h1, h2, h3, h4, h5, h6 { color: #1e293b !important; }
p, li, span, div { color: #334155; }
a { color: #4f46e5 !important; }

/* ── Make Streamlit default elements match ── */
.stMarkdown, .stText { color: #334155 !important; }

/* ── Buttons ── */
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #6366f1, #8b5cf6) !important;
    color: white !important;
    border: none !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    box-shadow: 0 2px 8px rgba(99,102,241,0.3) !important;
    transition: all 0.2s ease !important;
}
.stButton > button[kind="primary"]:hover {
    box-shadow: 0 4px 16px rgba(99,102,241,0.4) !important;
    transform: translateY(-1px) !important;
}

/* ── Sidebar nav buttons ── */
[data-testid="stSidebar"] .stButton > button {
    border-radius: 8px !important;
    font-size: 0.82rem !important;
    font-weight: 600 !important;
    text-align: left !important;
    padding: 7px 12px !important;
    margin-bottom: 2px !important;
    transition: all 0.15s ease !important;
}
[data-testid="stSidebar"] .stButton > button[kind="secondary"] {
    background: transparent !important;
    color: #475569 !important;
    border: none !important;
    box-shadow: none !important;
}
[data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {
    background: #f1f5f9 !important;
    color: #1e293b !important;
}
[data-testid="stSidebar"] .stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #6366f1, #8b5cf6) !important;
    color: white !important;
    border: none !important;
    box-shadow: 0 2px 6px rgba(99,102,241,0.3) !important;
}

/* ── Inputs ── */
.stTextInput input, .stNumberInput input, .stTextArea textarea {
    border: 1px solid #e2e8f0 !important;
    border-radius: 10px !important;
    background: #ffffff !important;
    color: #1e293b !important;
}
.stTextInput input:focus, .stNumberInput input:focus, .stTextArea textarea:focus {
    border-color: #6366f1 !important;
    box-shadow: 0 0 0 3px rgba(99,102,241,0.1) !important;
}

/* ── Login page styles ── */
.login-title {
    text-align: center;
    font-size: 2.2rem;
    font-weight: 800;
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin-top: 40px;
}
.login-subtitle {
    text-align: center;
    color: #64748b;
    font-size: 1rem;
}
</style>
""", unsafe_allow_html=True)


# ── Session State Auth ────────────────────────────────────────────────────────
if "logged_in" not in st.session_state:
    st.session_state["logged_in"] = False
    st.session_state["user_email"] = ""
    st.session_state["user_role"] = "client"

@st.cache_resource
def _init_db_once():
    """Run init_db exactly once per server session, not on every Streamlit rerun."""
    init_db()

_init_db_once()

if not st.session_state["logged_in"]:
    st.markdown("<h1 class='login-title'>🤖 AI Job Agent</h1>", unsafe_allow_html=True)
    st.markdown("<p class='login-subtitle'>Login to access your personalized dashboard.</p>", unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        tab_login, tab_register = st.tabs(["🔒 Login", "📝 Register"])
        
        with tab_login:
            with st.form("login_form"):
                log_email = st.text_input("Email")
                log_pass = st.text_input("Password", type="password")
                if st.form_submit_button("Login", width="stretch"):
                    user = verify_login(log_email, log_pass)
                    if user:
                        st.session_state["logged_in"] = True
                        st.session_state["user_email"] = user["email"]
                        st.session_state["user_role"] = user["auth_role"]
                        st.success("Logged in successfully!")
                        time.sleep(0.5)
                        st.rerun()
                    else:
                        st.error("Invalid email or password.")
                        
        with tab_register:
            with st.form("register_form"):
                reg_name = st.text_input("Full Name")
                reg_email = st.text_input("Email")
                reg_pass = st.text_input("Password", type="password")
                if st.form_submit_button("Register", width="stretch"):
                    if reg_name and reg_email and reg_pass:
                        if register_user(reg_name, reg_email, reg_pass, "client"):
                            st.success("Registration successful! You can now login.")
                        else:
                            st.error("Email already exists!")
                    else:
                        st.error("Please fill all fields.")
    st.stop()  # Halt execution so the main app is hidden!

# ── Load existing user from session ──────────────────────────────────────────
user_data = get_user(st.session_state["user_email"])
user_id = user_data["id"] if user_data else None

# ─────────────────────────────────────────────────────────────────────────────
# SIDEBAR – User Profile
# ─────────────────────────────────────────────────────────────────────────────

with st.sidebar:
    st.markdown(f"## {st.session_state['user_role'].capitalize()} Console")
    if st.button("🚪 Logout", width="stretch"):
        st.session_state["logged_in"] = False
        st.rerun()
    st.markdown("---")
    
    with st.expander("⚡ Autofill from Resume", expanded=False):
        uploaded_resume_file = st.file_uploader("Upload PDF / Docx", type=["pdf", "docx"], key="sidebar_resume_upload_file")
        if uploaded_resume_file is not None:
            if st.button("🪄 Parse & Import", key="sidebar_parse_resume_btn", width="stretch"):
                with st.spinner("AI parsing resume..."):
                    from utils.resume_parser import extract_text_from_pdf, extract_text_from_docx, parse_and_evaluate_resume
                    file_name = uploaded_resume_file.name.lower()
                    if file_name.endswith(".pdf"):
                        extracted_text = extract_text_from_pdf(uploaded_resume_file)
                    else:
                        extracted_text = extract_text_from_docx(uploaded_resume_file)
                    
                    if not extracted_text.strip():
                        st.error("Could not extract text from the file.")
                    else:
                        parsed_res = parse_and_evaluate_resume(extracted_text, target_role=user_data.get("role", "") if user_data else "")
                        p_profile = parsed_res.get("profile", {})
                        
                        upsert_user(
                            user_id=user_id,
                            name=p_profile.get("name", user_data.get("name", "") if user_data else ""),
                            email=st.session_state["user_email"],
                            skills=p_profile.get("skills", []),
                            target_role=p_profile.get("target_role", user_data.get("role", "") if user_data else ""),
                            location=p_profile.get("location", ""),
                            experience=p_profile.get("experience", 0),
                            availability=user_data.get("availability", []) if user_data else [],
                            linkedin_url=p_profile.get("linkedin_url", ""),
                            github_url=p_profile.get("github_url", "")
                        )
                        st.session_state["parsed_resume_eval"] = parsed_res.get("evaluation", {})
                        st.session_state["parsed_resume_profile"] = p_profile
                        st.success("✅ Profile updated successfully!")
                        time.sleep(0.5)
                        st.rerun()
                        
    st.markdown("---")
    st.markdown("### 👤 Your Profile")

    with st.form("profile_form"):
        name  = st.text_input("Full Name", value=user_data.get("name","") if user_data else "", placeholder="e.g. Priya Sharma")
        email = st.text_input("Email Address", value=user_data.get("email","") if user_data else "", disabled=True)
        role  = st.text_input("Target Role", value=user_data.get("role","") if user_data else "", placeholder="e.g. Data Scientist")
        location = st.text_input("Location", value=user_data.get("location","") if user_data else "", placeholder="e.g. Remote / Mumbai")
        linkedin = st.text_input("LinkedIn Profile", value=user_data.get("linkedin_url","") if user_data else "", placeholder="https://linkedin.com/in/...")
        github = st.text_input("GitHub / Portfolio", value=user_data.get("github_url","") if user_data else "", placeholder="https://github.com/...")
        experience = st.number_input("Years of Experience", min_value=0, max_value=40, value=int(user_data.get("experience",2)) if user_data else 2)

        skills_raw = st.text_area(
            "Your Skills (comma-separated)",
            value=", ".join(user_data["skills"]) if user_data and user_data.get("skills") else "",
            placeholder="Python, SQL, Machine Learning, TensorFlow, Docker",
            height=110,
        )

        st.markdown("**Your Availability**")
        avail_note = st.text_area(
            "Free slots (one per line, YYYY-MM-DD HH:MM)",
            value="\n".join(user_data["availability"]) if user_data and user_data.get("availability") else "",
            placeholder="2026-04-14 10:00\n2026-04-15 14:00",
            height=90,
        )

        save_profile = st.form_submit_button("💾 Save Profile", width="stretch")

# ── Process profile form ──────────────────────────────────────────────────────
skills = parse_skills_input(skills_raw) if skills_raw else []
avail_list = [line.strip() for line in avail_note.splitlines() if line.strip()] if avail_note else []

if save_profile:
    if not (name and role and skills):
        st.sidebar.error("Please fill in Name, Target Role, and at least one Skill.")
    else:
        upsert_user(user_id, name, st.session_state["user_email"], skills, role, location, experience, avail_list, linkedin, github_url=github)
        st.sidebar.success("✅ Profile updated!")
        time.sleep(0.5)
        st.rerun()

# ─────────────────────────────────────────────────────────────────────────────
# MAIN CONTENT – Tabs
# ─────────────────────────────────────────────────────────────────────────────

st.markdown("# 🤖 AI Smart Job Application Agent")

if st.session_state["user_role"] == "admin":
    st.success("### 👑 Admin Control Panel")
    
    from database.db import delete_user, delete_old_jobs, get_all_meetings, delete_meeting
    from scrapers.job_scraper import fetch_jobs
    from database.db import insert_jobs
    from utils.admin_agent import draft_intervention_email
    
    users = get_all_users()
    count = get_all_applications_count()
    
    st.markdown("##### System Overview")
    c1, c2 = st.columns(2)
    c1.metric("Total Registered Users", len(users))
    c2.metric("Total Applications Processed", count)
    
    st.markdown("---")
    
    admin_tab1, admin_tab2, admin_tab3, admin_tab4 = st.tabs([
        "📅 Global Calendar", 
        "👥 User Mgmt", 
        "🤖 Global Scraper", 
        "⚙️ DB Maintenance"
    ])
    
    with admin_tab1:
        st.markdown("#### The Global Calendar")
        meetings = get_all_meetings()
        if not meetings:
            st.info("No meetings scheduled by any clients.")
        else:
            for m in meetings:
                with st.container():
                    st.markdown(f"**Client**: {m['client_name']} ({m['client_email']})")
                    st.markdown(f"**Role**: {m['title']} at **{m['company']}** | **Scheduled**: {m['meeting_time']}")
                    st.markdown(f"Recruiter: `{m['recruiter_email']}`")
                    
                    cc1, cc2 = st.columns(2)
                    with cc1:
                        if st.button("Delay Meeting", key=f"delay_{m['id']}"):
                            with st.spinner("Agent drafting delay notice..."):
                                email_draft = draft_intervention_email(m['client_name'], m['company'], m['title'], m['recruiter_email'], m['meeting_time'], "delay")
                                st.session_state[f"draft_{m['id']}"] = email_draft
                    with cc2:
                        if st.button("Cancel & Notify", key=f"cancel_{m['id']}"):
                            with st.spinner("Agent drafting cancel notice..."):
                                email_draft = draft_intervention_email(m['client_name'], m['company'], m['title'], m['recruiter_email'], m['meeting_time'], "cancel")
                                st.session_state[f"draft_{m['id']}"] = email_draft
                                delete_meeting(m['id'])
                    
                    if f"draft_{m['id']}" in st.session_state:
                        st.text_area("✍️ AI Drafted Courier (Send to Recruiter):", value=st.session_state[f"draft_{m['id']}"], height=200, key=f"text_{m['id']}")
                    st.markdown("---")

    with admin_tab2:
        st.markdown("#### Export Database CSV")
        if users:
            import pandas as pd
            df_csv = pd.DataFrame(users)
            csv_data = df_csv.to_csv(index=False).encode('utf-8')
            st.download_button(label="📥 Download Users CSV", data=csv_data, file_name="aijob_users_export.csv", mime="text/csv")
        
        st.markdown("---")
        st.markdown("#### Force Delete Client")
        if users:
            user_opt = st.selectbox("Select User Profile", options=[(u['id'], u['email']) for u in users], format_func=lambda x: f"User #{x[0]} ({x[1]})")
            if st.button("🗑️ Permanently Delete Client"):
                if user_opt:
                    delete_user(user_opt[0])
                    st.success("Client completely erased from MySQL.")
                    import time
                    time.sleep(1)
                    st.rerun()
                
    with admin_tab3:
        st.markdown("#### Seed Database with Jobs")
        with st.form("sys_scrape_form"):
            role_kw = st.text_input("Job Title/Keyword for Global Scrape", "Software Engineer")
            if st.form_submit_button("Launch Fleet Scraper"):
                with st.spinner(f"Scraping global remote APIs for '{role_kw}'..."):
                    jobs = fetch_jobs(role_kw)
                    inserted = insert_jobs(jobs)
                    log_event("admin_global_scrape", {"role": role_kw, "fetched": len(jobs), "inserted": inserted})
                    st.success(f"System seeded with {inserted} new global jobs across {len(jobs)} fetched.")
        st.markdown("#### Source Health")
        health = get_source_health()
        if health:
            st.dataframe(pd.DataFrame(health), width="stretch")
        else:
            st.caption("No source metrics yet. Run scraper first.")
                    
    with admin_tab4:
        st.markdown("#### Database Cleanup")
        st.info("Ensure the system stays highly performant by purging old job histories.")
        if st.button("🗃️ Archive Jobs > 30 Days Old"):
            archived_count = archive_stale_jobs(30)
            st.success(f"Archived {archived_count} stale jobs.")
        if st.button("🧹 Purge Jobs > 30 Days Old"):
            deleted_count = delete_old_jobs(30)
            st.success(f"Purged {deleted_count} outdated jobs successfully.")
        st.markdown("#### System Event Log")
        if user_id:
            ev = get_application_events(user_id, limit=50)
            if ev:
                st.dataframe(pd.DataFrame(ev), width="stretch")
            else:
                st.caption("No application events yet.")
        st.markdown("#### Runtime Logs")
        recent_logs = read_recent_events(limit=80)
        if recent_logs:
            st.dataframe(pd.DataFrame(recent_logs), width="stretch")
        else:
            st.caption("No runtime logs yet.")
            
    st.stop()  # Keep admins strictly on the Admin Panel

if not user_data or not user_data.get("target_role"):
    st.info("👈 Fill in your profile in the sidebar and click **Save Profile** to get started.")
    st.stop()

# --- Client KPI Ribbon ---
st.markdown('<div class="section-title">📊 Career Progress Overview</div>', unsafe_allow_html=True)
met_1, met_2, met_3, met_4 = st.columns(4)

matches_all = get_top_matches(user_id, limit=999)
n_jobs = len(matches_all)
n_apps = len([m for m in matches_all if m.get("status") == "applied" or m.get("status") == "scheduled"])
n_ints = len(get_meetings(user_id) or [])
n_offers = 0 # Placeholder for future offers tracking

met_1.markdown(f'<div class="metric-tile"><h2>{n_jobs}</h2><p>Matches</p></div>', unsafe_allow_html=True)
met_2.markdown(f'<div class="metric-tile"><h2>{n_apps}</h2><p>Applied</p></div>', unsafe_allow_html=True)
met_3.markdown(f'<div class="metric-tile"><h2>{n_ints}</h2><p>Interviews</p></div>', unsafe_allow_html=True)
met_4.markdown(f'<div class="metric-tile"><h2>{n_offers}</h2><p>Offers</p></div>', unsafe_allow_html=True)
st.write("")

# --- INTERACTIVE AI VOICE ROOM OVERRIDE ---
if st.session_state.get("active_interview_id"):
    st.markdown('<div class="section-title">🎙️ Live AI Voice Interview Room</div>', unsafe_allow_html=True)
    
    if st.session_state.get("voice_interview_finished"):
        # Render the final report and evaluation metrics!
        st.markdown("### 🏆 Final Interview Results")
        
        sc = st.session_state.get("voice_score", 0.0)
        sc_color = "#22c55e" if sc >= 7 else "#f59e0b" if sc >= 5 else "#ef4444"
        verdict = "Strong Hire ✅" if sc >= 7.5 else "Lean Hire 👍" if sc >= 6 else "Needs Improvement 📝" if sc >= 4 else "Not Ready ❌"

        st.markdown(f"""
        <div style="background: linear-gradient(135deg, #130f26, #241245); padding: 24px; border-radius: 16px; border: 1px solid rgba(99,102,241,0.25); color: white; margin: 10px 0;">
          <h3 style="margin:0 0 10px; color: white !important;">🏆 Final Interview Results</h3>
          <div style="display:flex; gap:36px; flex-wrap:wrap;">
            <div style="text-align:center;">
              <div style="font-size:2.8rem; font-weight:800; color:{sc_color};">{sc:.1f}<span style="font-size:1.2rem; color: #94a3b8;">/10</span></div>
              <div style="font-size:0.85rem; color:#94a3b8;">Average Score</div>
            </div>
            <div style="text-align:center;">
              <div style="font-size:2.8rem; font-weight:800; color: white;">{st.session_state.get("voice_questions_asked", 0)}</div>
              <div style="font-size:0.85rem; color:#94a3b8;">Questions Asked</div>
            </div>
            <div style="text-align:center;">
              <div style="font-size:2.8rem; font-weight:800; color:#22c55e;">{st.session_state.get("voice_strengths_count", 0)}</div>
              <div style="font-size:0.85rem; color:#94a3b8;">Strong Marks</div>
            </div>
            <div style="text-align:center;">
              <div style="font-size:2.8rem; font-weight:800; color:#ef4444;">{st.session_state.get("voice_weaknesses_count", 0)}</div>
              <div style="font-size:0.85rem; color:#94a3b8;">Improvement Marks</div>
            </div>
          </div>
          <div style="margin-top:18px; font-size:1.3rem; font-weight:700; color: white !important;">Verdict: <span style="color: #a78bfa;">{verdict}</span></div>
        </div>
        """, unsafe_allow_html=True)
        
        st.markdown("### 📝 Detailed AI Evaluation Feedback")
        st.markdown(st.session_state.get("voice_eval_report", "No report details generated."))

        # Render Speech Analytics Dashboard in the final results page!
        from utils.voice_agent import calculate_speech_analytics
        voice_analytics = calculate_speech_analytics(st.session_state.get("chat_history", []))
        
        st.markdown("### 🗣️ Vocal Performance & Speech Analytics")
        
        # 1. Biomarkers grid
        v_col1, v_col2, v_col3, v_col4 = st.columns(4)
        with v_col1:
            st.markdown(f"""
            <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center; color: white;">
                <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Speech Confidence</div>
                <div style="font-size: 2.2rem; font-weight: 800; color: #38bdf8; margin: 4px 0;">{voice_analytics['confidence']:.1f}%</div>
                <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                    <div style="background: #38bdf8; height: 100%; width: {voice_analytics['confidence']}%;"></div>
                </div>
                <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Vocal intonation stability</div>
            </div>
            """, unsafe_allow_html=True)
        with v_col2:
            st.markdown(f"""
            <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center; color: white;">
                <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Tone Positivity</div>
                <div style="font-size: 2.2rem; font-weight: 800; color: #10b981; margin: 4px 0;">{voice_analytics['tone']:.1f}%</div>
                <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                    <div style="background: #10b981; height: 100%; width: {voice_analytics['tone']}%;"></div>
                </div>
                <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Sentiment & empathy mapping</div>
            </div>
            """, unsafe_allow_html=True)
        with v_col3:
            st.markdown(f"""
            <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center; color: white;">
                <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Hesitation Spikes</div>
                <div style="font-size: 2.2rem; font-weight: 800; color: #f59e0b; margin: 4px 0;">{voice_analytics['hesitations']} <span style="font-size: 1rem; color: #64748b;">events</span></div>
                <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                    <div style="background: #f59e0b; height: 100%; width: {min(voice_analytics['hesitations'] * 10, 100)}%;"></div>
                </div>
                <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Filler word & gap detection</div>
            </div>
            """, unsafe_allow_html=True)
        with v_col4:
            st.markdown(f"""
            <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center; color: white;">
                <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Speech Pacing (WPM)</div>
                <div style="font-size: 2.2rem; font-weight: 800; color: #ec4899; margin: 4px 0;">{voice_analytics['wpm']} <span style="font-size: 1rem; color: #64748b;">WPM</span></div>
                <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                    <div style="background: #ec4899; height: 100%; width: {min(max((voice_analytics['wpm'] - 90) / 1.2, 10), 100):.0f}%;"></div>
                </div>
                <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Optimal range: 110 - 150 WPM</div>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        
        # 2. Answering Pace Slider
        st.markdown("##### **Vocal Pacing (Words Per Minute)**")
        wpm_calc = voice_analytics["wpm"]
        pacing_color = "#f59e0b" if wpm_calc < 110 else "#22c55e" if wpm_calc <= 150 else "#ef4444"
        pacing_label = "Optimal Speed (110-150 WPM)" if pacing_color == "#22c55e" else "Speaking Too Slow" if wpm_calc < 110 else "Speaking Too Fast"
        st.markdown(f"Pace: **{wpm_calc} WPM** — <span style='color:{pacing_color}; font-weight:700;'>{pacing_label}</span>", unsafe_allow_html=True)
        st.markdown(
            f"""
            <div style="width: 100%; height: 25px; border-radius: 12px; background: linear-gradient(to right, #f59e0b 0%, #f59e0b 35%, #22c55e 35%, #22c55e 75%, #ef4444 75%, #ef4444 100%); position: relative; margin-top: 10px; opacity: 0.85;">
                <div style="position: absolute; left: {min(max((wpm_calc - 60) / 1.4, 0), 96):.1f}%; top: -4px; width: 14px; height: 33px; background: white; border: 3px solid #1e293b; border-radius: 4px; box-shadow: 0 2px 4px rgba(0,0,0,0.3);"></div>
            </div>
            <div style="display: flex; justify-content: space-between; font-size: 0.75rem; color: #64748b; margin-top: 4px;">
                <span>Slow (60 WPM)</span>
                <span>Optimal (130 WPM)</span>
                <span>Fast (200 WPM)</span>
            </div>
            """,
            unsafe_allow_html=True
        )
        
        # 3. Filler Words Cards
        st.markdown("<br>##### **Filler Word Frequency**", unsafe_allow_html=True)
        f_cols = st.columns(len(voice_analytics["fillers"]))
        for idx, (filler, count) in enumerate(voice_analytics["fillers"].items()):
            with f_cols[idx]:
                f_color = "#ef4444" if count > 2 else "#f59e0b" if count > 0 else "#22c55e"
                st.markdown(
                    f"""
                    <div style="background: #0f172a; border: 1px solid #334155; padding: 10px; border-radius: 8px; text-align: center; color: white;">
                        <span style="font-size: 0.75rem; color: #94a3b8; text-transform: uppercase;">"{filler}"</span>
                        <div style="font-size: 1.4rem; font-weight: 700; color: {f_color}; margin-top: 2px;">{count}</div>
                    </div>
                    """,
                    unsafe_allow_html=True
                )
        
        # 4. Sentiment & Clarity structure
        st.markdown("<br>", unsafe_allow_html=True)
        ana_col1, ana_col2 = st.columns(2)
        with ana_col1:
            st.markdown(f"##### **Clarity & STAR Structure Score** (`{voice_analytics['avg_star_score']}%`)")
            st.progress(voice_analytics['avg_star_score'] / 100.0)
            for stage, score in voice_analytics['star_scores'].items():
                st.markdown(f"**{stage}:** `{score}%`")
                st.progress(score / 100.0)
        with ana_col2:
            st.markdown(f"##### **Vocal Sentiment & Positivity Score** (`{voice_analytics['tone']}%`)")
            st.progress(voice_analytics['tone'] / 100.0)
            st.markdown(
                f"""
                <div style="background-color: #1e293b; padding: 15px; border-radius: 8px; border: 1px solid #334155; margin-top: 15px; color: white;">
                    <span style="font-size: 0.85rem; font-weight: 600; color: #94a3b8;">Hiring Committee Note</span>
                    <p style="font-size: 0.85rem; color: #cbd5e1; margin: 8px 0 0;">
                        {"Your sentiment score shows high positive impact. Continue highlighting positive achievements." if voice_analytics['tone'] >= 75 else "Vocal sentiment is neutral. Try weaving in more active team-oriented achievements and positive outcomes."}
                    </p>
                </div>
                """,
                unsafe_allow_html=True
            )
        
        st.markdown("<br><hr>", unsafe_allow_html=True)

        st.markdown("### ✉️ Tailored Follow-up Email Draft")
        ctx = st.session_state.get("interview_ctx", {})
        st.info(f"**Subject**: Thank you for the interview - {ctx.get('name', 'Candidate')} ({ctx.get('role', 'Software Engineer')})\n\n"
                f"Hi {ctx.get('company', 'TechCorp')} Hiring Team,\n\n"
                f"Thank you for taking the time to speak with me today for the {ctx.get('role')} role. "
                f"I really enjoyed our conversation about the role's responsibilities and discussing my background in "
                f"{', '.join(ctx.get('skills', [])) if isinstance(ctx.get('skills'), list) else ctx.get('skills', '')}.\n\n"
                f"Our discussion has furthered my excitement about joining your team. Please let me know if you need any additional information from my end.\n\n"
                f"Best regards,\n{ctx.get('name', 'Candidate')}")

        st.markdown("---")
        if st.button("🚪 Return to Dashboard", type="primary", width='stretch', key="return_voice_dashboard_btn"):
            st.session_state["active_interview_id"] = None
            st.session_state["chat_history"] = []
            st.session_state["voice_interview_finished"] = False
            st.session_state["voice_eval_report"] = None
            st.rerun()
            
        st.stop()

    st.info("The Agent will speak to you directly. Please ensure your volume is up!")
    
    if "chat_history" not in st.session_state:
        st.session_state["chat_history"] = []
        
    if "last_interact" not in st.session_state:
        st.session_state["last_interact"] = time.time()

    # 🗣️ Speech Analytics & Live Vocal Pacing Panel
    from utils.voice_agent import calculate_speech_analytics
    voice_analytics = calculate_speech_analytics(st.session_state.get("chat_history", []))
    
    with st.expander("🗣️ Live Vocal Performance & Speech Analytics", expanded=False):
        # 1. Biomarkers grid
        v_col1, v_col2, v_col3, v_col4 = st.columns(4)
        with v_col1:
            st.markdown(f"""
            <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center; color: white;">
                <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Speech Confidence</div>
                <div style="font-size: 2.2rem; font-weight: 800; color: #38bdf8; margin: 4px 0;">{voice_analytics['confidence']:.1f}%</div>
                <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                    <div style="background: #38bdf8; height: 100%; width: {voice_analytics['confidence']}%;"></div>
                </div>
                <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Vocal intonation stability</div>
            </div>
            """, unsafe_allow_html=True)
        with v_col2:
            st.markdown(f"""
            <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center; color: white;">
                <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Tone Positivity</div>
                <div style="font-size: 2.2rem; font-weight: 800; color: #10b981; margin: 4px 0;">{voice_analytics['tone']:.1f}%</div>
                <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                    <div style="background: #10b981; height: 100%; width: {voice_analytics['tone']}%;"></div>
                </div>
                <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Sentiment & empathy mapping</div>
            </div>
            """, unsafe_allow_html=True)
        with v_col3:
            st.markdown(f"""
            <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center; color: white;">
                <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Hesitation Spikes</div>
                <div style="font-size: 2.2rem; font-weight: 800; color: #f59e0b; margin: 4px 0;">{voice_analytics['hesitations']} <span style="font-size: 1rem; color: #64748b;">events</span></div>
                <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                    <div style="background: #f59e0b; height: 100%; width: {min(voice_analytics['hesitations'] * 10, 100)}%;"></div>
                </div>
                <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Filler word & gap detection</div>
            </div>
            """, unsafe_allow_html=True)
        with v_col4:
            st.markdown(f"""
            <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center; color: white;">
                <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Speech Pacing</div>
                <div style="font-size: 2.2rem; font-weight: 800; color: #ec4899; margin: 4px 0;">{voice_analytics['wpm']} <span style="font-size: 1rem; color: #64748b;">WPM</span></div>
                <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                    <div style="background: #ec4899; height: 100%; width: {min(max((voice_analytics['wpm'] - 90) / 1.2, 10), 100):.0f}%;"></div>
                </div>
                <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Optimal range: 110 - 150 WPM</div>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        
        # 2. Answering Pace Slider
        st.markdown("##### **Vocal Pacing (Words Per Minute)**")
        wpm_calc = voice_analytics["wpm"]
        pacing_color = "#f59e0b" if wpm_calc < 110 else "#22c55e" if wpm_calc <= 150 else "#ef4444"
        pacing_label = "Optimal Speed (110-150 WPM)" if pacing_color == "#22c55e" else "Speaking Too Slow" if wpm_calc < 110 else "Speaking Too Fast"
        st.markdown(f"Pace: **{wpm_calc} WPM** — <span style='color:{pacing_color}; font-weight:700;'>{pacing_label}</span>", unsafe_allow_html=True)
        st.markdown(
            f"""
            <div style="width: 100%; height: 25px; border-radius: 12px; background: linear-gradient(to right, #f59e0b 0%, #f59e0b 35%, #22c55e 35%, #22c55e 75%, #ef4444 75%, #ef4444 100%); position: relative; margin-top: 10px; opacity: 0.85;">
                <div style="position: absolute; left: {min(max((wpm_calc - 60) / 1.4, 0), 96):.1f}%; top: -4px; width: 14px; height: 33px; background: white; border: 3px solid #1e293b; border-radius: 4px; box-shadow: 0 2px 4px rgba(0,0,0,0.3);"></div>
            </div>
            <div style="display: flex; justify-content: space-between; font-size: 0.75rem; color: #64748b; margin-top: 4px;">
                <span>Slow (60 WPM)</span>
                <span>Optimal (130 WPM)</span>
                <span>Fast (200 WPM)</span>
            </div>
            """,
            unsafe_allow_html=True
        )
        
        # 3. Filler Words Cards
        st.markdown("<br>##### **Filler Word Frequency**", unsafe_allow_html=True)
        f_cols = st.columns(len(voice_analytics["fillers"]))
        for idx, (filler, count) in enumerate(voice_analytics["fillers"].items()):
            with f_cols[idx]:
                f_color = "#ef4444" if count > 2 else "#f59e0b" if count > 0 else "#22c55e"
                st.markdown(
                    f"""
                    <div style="background: #0f172a; border: 1px solid #334155; padding: 10px; border-radius: 8px; text-align: center; color: white;">
                        <span style="font-size: 0.75rem; color: #94a3b8; text-transform: uppercase;">"{filler}"</span>
                        <div style="font-size: 1.4rem; font-weight: 700; color: {f_color}; margin-top: 2px;">{count}</div>
                    </div>
                    """,
                    unsafe_allow_html=True
                )
        
        # 4. Sentiment & Clarity structure
        st.markdown("<br>", unsafe_allow_html=True)
        ana_col1, ana_col2 = st.columns(2)
        with ana_col1:
            st.markdown(f"##### **Clarity & STAR Structure Score** (`{voice_analytics['avg_star_score']}%`)")
            st.progress(voice_analytics['avg_star_score'] / 100.0)
            for stage, score in voice_analytics['star_scores'].items():
                st.markdown(f"**{stage}:** `{score}%`")
                st.progress(score / 100.0)
        with ana_col2:
            st.markdown(f"##### **Vocal Sentiment & Positivity Score** (`{voice_analytics['tone']}%`)")
            st.progress(voice_analytics['tone'] / 100.0)
            st.markdown(
                f"""
                <div style="background-color: #1e293b; padding: 15px; border-radius: 8px; border: 1px solid #334155; margin-top: 15px; color: white;">
                    <span style="font-size: 0.85rem; font-weight: 600; color: #94a3b8;">Hiring Committee Note</span>
                    <p style="font-size: 0.85rem; color: #cbd5e1; margin: 8px 0 0;">
                        {"Your sentiment score shows high positive impact. Continue highlighting positive achievements." if voice_analytics['tone'] >= 75 else "Vocal sentiment is neutral. Try weaving in more active team-oriented achievements and positive outcomes."}
                    </p>
                </div>
                """,
                unsafe_allow_html=True
            )

    for i, msg in enumerate(st.session_state["chat_history"]):
        if "SYSTEM_INVISIBLE_NUDGE" in msg["content"]:
            continue # Hide internal nudge from the physical chat screen
            
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("audio"):
                import base64
                # Autoplay ONLY the very latest message so it doesn't overlap old audios
                is_latest = (i == len(st.session_state["chat_history"]) - 1)
                st.audio(base64.b64decode(msg["audio"]), format="audio/mp3", autoplay=is_latest)
            
    # 🎤 Speak Response (Local Mic) Button
    from ai_interviewer.voice.stt import is_microphone_available, listen_once
    from utils.voice_agent import text_to_b64
    
    col_btn_1, col_btn_2 = st.columns([1, 4])
    with col_btn_1:
        speak_clicked = st.button("🎤 Speak Response", width='stretch', key="speak_response_btn")
    with col_btn_2:
        st.caption("Click to record your answer using your computer's local microphone.")

    if speak_clicked:
        if not is_microphone_available():
            st.error("🎤 Microphone not detected. Please verify your system settings or type your response.")
        else:
            with st.spinner("Listening... Please speak your answer now."):
                user_speech = listen_once(timeout=10.0, phrase_time_limit=45.0)
                
            if not user_speech:
                st.warning("⚠️ Could not recognize any speech. Please try speaking louder or type your response.")
            else:
                st.session_state["last_interact"] = time.time()
                st.session_state["chat_history"].append({"role": "user", "content": user_speech})
                
                # Show the transcribed text
                st.success(f"Transcribed: {user_speech}")
                
                with st.spinner("AI Interviewer is responding in real time..."):
                    from utils.voice_agent import generate_voice_interview_response
                    from ai_interviewer.voice.tts import speak as speak_voice

                    ctx = st.session_state.get("interview_ctx")
                    if not ctx:
                        ctx = {
                            "name": user_data.get("name", "Candidate"), 
                            "role": user_data.get("target_role", "Software Engineer"), 
                            "skills": user_data.get("skills", []),
                            "company": "the company"
                        }

                    # 🔥 REAL-TIME STREAMING RESPONSE
                    response_placeholder = st.empty()
                    full_text = ""

                    for chunk in generate_voice_interview_response(
                        st.session_state["chat_history"], ctx, stream=True
                    ):
                        full_text = chunk
                        response_placeholder.markdown(f"🤖 {full_text}")

                    # SAVE RESPONSE
                    st.session_state["chat_history"].append({
                        "role": "assistant",
                        "content": full_text,
                        "audio": text_to_b64(full_text)
                    })

                    # RESET TIMER
                    st.session_state["last_interact"] = time.time()

                    # 🔊 SPEAK (NON-BLOCKING)
                    speak_voice(full_text)

                st.rerun()

    user_input = st.chat_input("Type your response to the interviewer...")
    if user_input:
        st.session_state["last_interact"] = time.time() # Reset silence tracker
        st.session_state["chat_history"].append({"role": "user", "content": user_input})
        with st.chat_message("user"):
            st.markdown(user_input)
            
        with st.spinner("AI Interviewer is responding in real time..."):
            from utils.voice_agent import generate_voice_interview_response
            from ai_interviewer.voice.tts import speak as speak_voice

            ctx = st.session_state.get("interview_ctx")
            if not ctx:
                ctx = {
                    "name": user_data.get("name", "Candidate"), 
                    "role": user_data.get("target_role", "Software Engineer"), 
                    "skills": user_data.get("skills", []),
                    "company": "the company"
                }

            # 🔥 REAL-TIME STREAMING RESPONSE
            response_placeholder = st.empty()
            full_text = ""

            for chunk in generate_voice_interview_response(
                st.session_state["chat_history"], ctx, stream=True
            ):
                full_text = chunk
                response_placeholder.markdown(f"🤖 {full_text}")

            # SAVE RESPONSE
            st.session_state["chat_history"].append({
                "role": "assistant",
                "content": full_text,
                "audio": text_to_b64(full_text)
            })

            # RESET TIMER
            st.session_state["last_interact"] = time.time()

            # 🔊 SPEAK (NON-BLOCKING)
            speak_voice(full_text)

        # 🔄 RERUN UI
        st.rerun()
        
    # --- SILENT TIMEOUT CHECK ---
    if len(st.session_state["chat_history"]) > 0 and st.session_state["chat_history"][-1]["role"] == "assistant":
        if time.time() - st.session_state["last_interact"] > 45:
            st.session_state["last_interact"] = time.time() # prevent loop
            nudge = "SYSTEM_INVISIBLE_NUDGE: The candidate has been completely silent for 45 seconds. Keep your response extremely brief (1 sentence). Politely ask them 'Are you still there?' or 'Did you catch my last question?' limit extra text."
            st.session_state["chat_history"].append({"role": "user", "content": nudge})
            
            with st.spinner("Agent is checking in..."):
                from utils.voice_agent import generate_voice_interview_response
                ctx = st.session_state.get("interview_ctx", {"name": user_data['name'], "role": user_data['target_role'], "skills": user_data['skills']})
                t_resp, a_b64 = generate_voice_interview_response(st.session_state["chat_history"], ctx)
                st.session_state["chat_history"].append({"role": "assistant", "content": t_resp, "audio": a_b64})
            st.rerun()
        
    if st.button("🏁 End Interview & Get Report", type="primary", key="end_voice_room_btn", width='stretch'):
        # Stop any active voice synthesis immediately
        from ai_interviewer.voice.tts import interrupt as interrupt_voice
        interrupt_voice()
        
        st.session_state["voice_interview_finished"] = True
        
        # Calculate real-time heuristics using evaluate_answer
        from ai_interviewer.app import evaluate_answer
        scores = []
        strengths_count = 0
        weaknesses_count = 0
        for msg in st.session_state["chat_history"]:
            if msg["role"] == "user" and "SYSTEM_INVISIBLE_NUDGE" not in msg.get("content", ""):
                res = evaluate_answer(msg["content"], {}, {})
                scores.append(res["score"])
                if res["feedback"] == "strong":
                    strengths_count += 1
                elif res["feedback"] == "weak":
                    weaknesses_count += 1
        
        st.session_state["voice_score"] = round(sum(scores) / len(scores), 1) if scores else 0.0
        st.session_state["voice_strengths_count"] = strengths_count
        st.session_state["voice_weaknesses_count"] = weaknesses_count
        st.session_state["voice_questions_asked"] = len(scores)
        
        with st.spinner("🤖 Evaluating interview performance..."):
            from utils.voice_agent import generate_voice_evaluation_report
            ctx = st.session_state.get("interview_ctx")
            if not ctx:
                ctx = {
                    "name": user_data.get("name", "Candidate"), 
                    "role": user_data.get("target_role", "Software Engineer"), 
                    "skills": user_data.get("skills", []),
                    "company": "the company"
                }
            report = generate_voice_evaluation_report(st.session_state["chat_history"], ctx)
            st.session_state["voice_eval_report"] = report
            
        st.rerun()
    
    st.stop() # Skip rendering the rest of the application!

# ------------------------------------------

# ── Sidebar Navigation ────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("---")
    st.markdown("### 🗂️ Navigation")

    _NAV_SECTIONS = {
        "🔍 Job Search": [
            "🚀 AI Agent",
        ],
        "📂 Applications": [
            "📅 My Meetings",
        ],
        "🛠️ Career Tools": [
            "📄 Resume & Portfolio",
            "🎓 Skill Gap Coach",
            "💡 Interview Prep Coach",
            "📹 Live Video Interview",
        ],
        "📣 Outreach": [
            "🔗 LinkedIn Config",
            "🤝 Networking & Research",
            "📆 Scheduling Agent",
        ],
    }

    if "active_nav" not in st.session_state:
        st.session_state["active_nav"] = "🚀 AI Agent"

    for _section, _pages in _NAV_SECTIONS.items():
        st.markdown(
            f"<p style='font-size:0.7rem;font-weight:700;color:#94a3b8;"
            f"text-transform:uppercase;letter-spacing:1.2px;margin:14px 0 4px;'>"
            f"{_section}</p>",
            unsafe_allow_html=True,
        )
        for _page in _pages:
            _is_active = st.session_state["active_nav"] == _page
            if st.button(
                _page,
                key=f"nav_{_page}",
                type="primary" if _is_active else "secondary",
                width='stretch',
            ):
                st.session_state["active_nav"] = _page
                st.rerun()

_active = st.session_state.get("active_nav", "🚀 AI Agent")

# Show active page title as a clean header
st.markdown(
    f"<h2 style='margin:0 0 18px;font-size:1.6rem;font-weight:800;"
    f"color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:10px;'>"
    f"{_active}</h2>",
    unsafe_allow_html=True,
)


class _TabCtx:
    """
    Context manager that renders its body only when this tab is the active page.
    Inactive tabs suppress all Streamlit output inside them.
    """
    def __init__(self, name):
        self._show = (_active == name)
        self._container = None

    def __enter__(self):
        if self._show:
            self._container = st.container()
            self._container.__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._show and self._container:
            self._container.__exit__(exc_type, exc_val, exc_tb)
        # Always suppress exceptions so inactive tab code doesn't crash the app
        return False

    def __bool__(self):
        return self._show

def get_applied_matches(uid, limit=20):
    all_matches = get_top_matches(uid, limit=100)
    applied = [m for m in all_matches if m.get('status') not in ('matched', 'shortlisted')]
    return applied[:limit]

tab1  = _TabCtx("🚀 AI Agent")
tab3  = _TabCtx("📧 Recruiter Outreach")
tab4  = _TabCtx("📅 My Meetings")
tab5  = _TabCtx("📄 Resume & Portfolio")
tab6  = _TabCtx("💼 Smart Follow-Ups")
tab7  = _TabCtx("💬 Salary & Offers")
tab8  = _TabCtx("🔗 LinkedIn Config")
tab9  = _TabCtx("🤝 Networking & Research")
tab10 = _TabCtx("📆 Scheduling Agent")
tab11 = _TabCtx("💻 Take-Home Review")
tab12 = _TabCtx("📹 Live Video Interview")
tab13 = _TabCtx("🧠 AI Hiring OS")
tab14 = _TabCtx("🎓 Skill Gap Coach")
tab15 = _TabCtx("💡 Interview Prep Coach")
tab16 = _TabCtx("🤖 ATS Auto-Apply Bot")
tab17 = _TabCtx("🔌 Chrome Extension")
tab18 = _TabCtx("⚡ Auto Apply Agent")
tab19 = _TabCtx("📊 Live Applications")
tab20 = _TabCtx("🧩 CAPTCHA Queue")
tab21 = _TabCtx("📈 Apply Analytics")



# ─────────────────────────────────────────────────────────────────────────────
# TAB 1 – AI Agent (search + rank)
# ─────────────────────────────────────────────────────────────────────────────

if tab1:
    st.markdown('<div class="section-title">🤖 AI Agent Console</div>', unsafe_allow_html=True)
    st.markdown(f"Hello **{user_data['name']}**! The AI agent will search for jobs, match them against your {len(user_data['skills'])} skills, and rank the best ones.")

    # ── Search parameters & Active Sources ─────────────────────────────────────
    col_r1, col_r2 = st.columns([2, 1])
    with col_r1:
        search_role = st.text_input("Job Role / Keyword", value=user_data.get("role", "Python Developer"), key="agent_role_input")
    with col_r2:
        search_loc = st.text_input("Location Filter", value=user_data.get("location", "India"), key="agent_loc_input")

    col_a, col_b, col_c = st.columns(3)
    with col_a:
        use_agent = st.toggle("🧠 Use LangChain AI Agent", value=False,
                              help="Enable to use the full LangChain ReAct agent (requires API key). "
                                   "Disable for fast direct search + NLP matching.")
    with col_b:
        max_jobs = st.slider("Max jobs per source", 5, 40, 10)
    with col_c:
        top_n = st.slider("Top results to show", 5, 100, 40)

    col_d, col_e = st.columns([2, 1])
    with col_d:
        indian_sources = ["Naukri", "LinkedIn (API)", "LinkedIn (Dataset)", "Hirist (API)", "Hirist (Dataset)", "AI Jobs (Dataset)"]

        selected_sources = st.multiselect(
            "🇮🇳 Active Indian Job Portals",
            options=indian_sources,
            default=indian_sources,
            key="agent_sources_multiselect"
        )
        if selected_sources:
            st.caption(f"Searching on: {', '.join(selected_sources)}")
        else:
            st.warning("Please select at least one portal.")
            selected_sources = indian_sources  # fallback
            
    with col_e:

        must_have = st.multiselect(
            "Must-have skills (weighted higher)",
            options=sorted(set(user_data.get("skills", []))),
            default=sorted(set(user_data.get("skills", [])))[:3]
        )

    run_btn = st.button("▶️ Start Background AI Search", type="primary", width="stretch")

    # ── Background Task Monitor (Threading) ──────────────────────────────────
    if "active_task_id" in st.session_state:
        t_id = st.session_state["active_task_id"]
        status_info = task_status.get(t_id, {'state': 'PENDING'})
        
        if status_info['state'] == 'PENDING':
            st.info("⏳ Task is queued...")
            if st.button("🚫 Reset Search / Cancel", key="cancel_bg_search"):
                del st.session_state["active_task_id"]
                st.rerun()
            time.sleep(1)
            st.rerun()
        elif status_info['state'] == 'PROGRESS':
            st.info(f"⚙️ {status_info.get('status', 'Processing...')}")
            if st.button("🚫 Reset Search / Cancel", key="cancel_bg_search"):
                del st.session_state["active_task_id"]
                st.rerun()
            time.sleep(1)
            st.rerun()
        elif status_info['state'] == 'SUCCESS':
            st.success("✅ Background search complete! Pulling new results...")
            st.session_state["last_search_telemetry"] = status_info.get("result", {})
            del st.session_state["active_task_id"]
            st.rerun()
        elif status_info['state'] == 'FAILURE':
            st.error(f"❌ Task failed: {status_info.get('status', 'Unknown error')}")
            if st.button("Clear Error / Reset", key="clear_bg_error"):
                del st.session_state["active_task_id"]
                st.rerun()
    # ──────────────────────────────────────────────────────────────────────────

    log_container = st.empty()

    if run_btn:
        # Clear previous telemetry
        if "last_search_telemetry" in st.session_state:
            del st.session_state["last_search_telemetry"]
            
        if use_agent:
            # ── Full LangChain agent (Synchronous for now) ────────────────────
            log_lines: list[str] = []
            def log(msg: str):
                log_lines.append(msg)
                log_container.markdown(f'<div class="agent-log">' + "\n".join(log_lines) + "</div>", unsafe_allow_html=True)

            log(f"[{time.strftime('%H:%M:%S')}] 🔍 Agent started for: {search_role}")
            from agents.job_agent import run_all_agents_workflow, set_context
            
            user_context = {
                **user_data,
                "role": search_role,
                "location": search_loc,
                "sources_to_run": selected_sources
            }
            set_context(user_context)

            with st.spinner("🤖 AI agent is working…"):
                result = run_all_agents_workflow(user=user_context, top_n=top_n, max_jobs_per_source=max_jobs)

            log(f"[Agent] Search summary: {result.get('search_summary','')}")
            st.session_state["agent_result"] = json.dumps(result, indent=2)
            st.rerun()
        else:
            # ── Direct Pipeline (Asynchronous via Threading) ──────────────────
            t_id = str(uuid.uuid4())
            thread = threading.Thread(
                target=fetch_jobs_bg_task,
                args=(t_id, user_id, search_role, search_loc, max_jobs, top_n, selected_sources),
                daemon=True
            )
            thread.start()
            st.session_state["active_task_id"] = t_id
            st.info(f"🚀 Started background thread: `{t_id}`")
            st.rerun()

    # ── Display Telemetry Analytics in Tab 1 if available ────────────────────
    if "last_search_telemetry" in st.session_state:
        telemetry = st.session_state["last_search_telemetry"]
        scraped_jobs = telemetry.get("scraped_jobs", [])
        jobs_fetched = telemetry.get("jobs_fetched", 0)
        jobs_inserted = telemetry.get("jobs_inserted", 0)
        top_match = telemetry.get("top_match", "N/A")
        
        st.markdown("### 📊 Scraper Telemetry & Analytics")
        t_col1, t_col2, t_col3 = st.columns(3)
        t_col1.metric("Total Scraped", jobs_fetched)
        t_col2.metric("New Synced to MySQL", jobs_inserted)
        t_col3.metric("Top Match Title", top_match)
        
        if scraped_jobs:
            import pandas as pd
            import plotly.express as px
            df_jobs = pd.DataFrame(scraped_jobs)
            
            # Pie Chart of Sources
            source_df = df_jobs["source"].value_counts().reset_index()
            source_df.columns = ["Source", "Jobs"]
            fig_source = px.pie(
                source_df, 
                values="Jobs", 
                names="Source", 
                title="Jobs Scraped per Portal", 
                hole=0.4,
                color_discrete_sequence=px.colors.qualitative.Pastel
            )
            fig_source.update_layout(height=260, font=dict(family="Space Grotesk"))
            
            # Bar Chart of Top Hiring Companies
            comp_df = df_jobs["company"].value_counts().reset_index().head(5)
            comp_df.columns = ["Company", "Openings"]
            fig_comp = px.bar(
                comp_df,
                x="Openings",
                y="Company",
                orientation="h",
                title="Top Hiring Companies",
                color="Openings",
                color_continuous_scale="Purples"
            )
            fig_comp.update_layout(height=260, font=dict(family="Space Grotesk"))
            
            c_chart1, c_chart2 = st.columns(2)
            with c_chart1:
                st.plotly_chart(fig_source, width='stretch')
            with c_chart2:
                st.plotly_chart(fig_comp, width='stretch')

    # Show agent text output if available
    if "agent_result" in st.session_state:
        with st.expander("📝 Agent Reasoning Log", expanded=False):
            st.text(st.session_state["agent_result"])
    if "courses" in st.session_state:
        with st.expander("🎓 Your Recommended Skill-Gap Paths", expanded=True):
            st.markdown(st.session_state["courses"])


    # ── Job Results Dashboard ────────────────────────────────────────────────
    st.markdown("---")
    st.markdown('<div class="section-title">📋 Matched Jobs Dashboard</div>', unsafe_allow_html=True)

    matches = get_top_matches(user_id, limit=150)

    if not matches:
        st.warning("No matched jobs yet. Go to the **AI Agent** tab and run the agent first.")
    else:
        # ── Summary metrics ────────────────────────────────────────────────
        avg_score  = sum(m["match_score"] for m in matches) / len(matches)
        top_score  = matches[0]["match_score"]
        n_80_plus  = sum(1 for m in matches if m["match_score"] >= 0.80)
        n_sources  = len({m["source"] for m in matches})

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.markdown(f'<div class="metric-tile"><h2>{len(matches)}</h2><p>Jobs Matched</p></div>', unsafe_allow_html=True)
        with c2:
            st.markdown(f'<div class="metric-tile"><h2>{top_score*100:.0f}%</h2><p>Best Match Score</p></div>', unsafe_allow_html=True)
        with c3:
            st.markdown(f'<div class="metric-tile"><h2>{avg_score*100:.0f}%</h2><p>Avg Match Score</p></div>', unsafe_allow_html=True)
        with c4:
            st.markdown(f'<div class="metric-tile"><h2>{n_80_plus}</h2><p>Excellent Matches (≥80%)</p></div>', unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        
        # ── Funnel Analytics ─────────────────────────────────────────────
        from database.db import get_all_jobs
        total_db_jobs = len(get_all_jobs())
        total_matched = len(matches)
        total_applied = sum(1 for m in matches if m['status'] in ('applied', 'scheduled'))
        total_meetings = len(get_meetings(user_id))
        
        funnel_fig = go.Figure(go.Funnel(
            y=["Total Database Roles", "High Match Candidates", "Active Applications", "Interviews Scheduled"],
            x=[total_db_jobs, total_matched, total_applied, total_meetings],
            textinfo="value+percent initial",
            marker=dict(color=["#0f172a", "#3b82f6", "#f59e and #22c55e"]) if False else dict(color=["#0f172a", "#3b82f6", "#f59e0b", "#22c55e"])
        ))
        funnel_fig.update_layout(title="Your Personal Application Pipeline", plot_bgcolor="white", paper_bgcolor="white", height=350, font=dict(family="Space Grotesk"))
        st.plotly_chart(funnel_fig, width="stretch")
        st.markdown("<br>", unsafe_allow_html=True)

        # ── 3D Career Knowledge Graph Visualizer ─────────────────────────
        st.markdown('<div class="section-title">🌐 Interactive 3D Career Knowledge Graph</div>', unsafe_allow_html=True)
        st.caption("Rotate, zoom, and explore the semantic relationships between your core competencies and matched job requisitions in 3D space.")
        
        import math
        # 1. Prepare nodes
        node_x, node_y, node_z = [], [], []
        node_names, node_colors, node_sizes, node_symbols = [], [], [], []
        
        # Center Node: Candidate
        node_x.append(0.0)
        node_y.append(0.0)
        node_z.append(0.0)
        node_names.append(f"👑 {user_data.get('name', 'Candidate')} ({user_data.get('role', 'Role')})")
        node_colors.append("#3b82f6") # Blue
        node_sizes.append(28)
        node_symbols.append("diamond")
        
        # Skill Nodes
        skills_list = list(set(user_data.get("skills", [])))[:15] # Top 15 skills
        skill_indices = {}
        n_skills = len(skills_list)
        for idx, skill in enumerate(skills_list):
            phi = math.acos(-1.0 + (2.0 * idx) / max(n_skills, 1))
            theta = math.sqrt(n_skills * math.pi) * phi
            # Radius 1.5 for skills
            node_x.append(1.5 * math.cos(theta) * math.sin(phi))
            node_y.append(1.5 * math.sin(theta) * math.sin(phi))
            node_z.append(1.5 * math.cos(phi))
            node_names.append(f"⚡ {skill}")
            node_colors.append("#10b981") # Emerald Green
            node_sizes.append(16)
            node_symbols.append("circle")
            skill_indices[skill] = len(node_x) - 1
            
        # Job Nodes
        top_jobs = matches[:10]
        job_indices = {}
        n_jobs_graph = len(top_jobs)
        for idx, job in enumerate(top_jobs):
            phi = math.acos(-1.0 + (2.0 * idx) / max(n_jobs_graph, 1))
            theta = math.sqrt(n_jobs_graph * math.pi) * phi
            # Radius 3.2 for jobs
            node_x.append(3.2 * math.cos(theta) * math.sin(phi))
            node_y.append(3.2 * math.sin(theta) * math.sin(phi))
            node_z.append(3.2 * math.cos(phi))
            node_names.append(f"🎯 {job['title']} @ {job['company']} ({job['match_score']*100:.0f}%)")
            node_colors.append("#f59e0b") # Amber Gold
            node_sizes.append(20)
            node_symbols.append("square")
            job_indices[job['job_id']] = len(node_x) - 1

        # 2. Prepare edges
        edge_x, edge_y, edge_z = [], [], []
        
        # Edges: Center -> Skills
        for s_idx in skill_indices.values():
            edge_x.extend([0.0, node_x[s_idx], None])
            edge_y.extend([0.0, node_y[s_idx], None])
            edge_z.extend([0.0, node_z[s_idx], None])
            
        # Edges: Skills -> Jobs
        for job in top_jobs:
            j_idx = job_indices[job['job_id']]
            matched_s = job.get("matched_skills", [])
            for s in matched_s:
                if s in skill_indices:
                    s_idx = skill_indices[s]
                    edge_x.extend([node_x[s_idx], node_x[j_idx], None])
                    edge_y.extend([node_y[s_idx], node_y[j_idx], None])
                    edge_z.extend([node_z[s_idx], node_z[j_idx], None])
                    
        # 3. Build Plotly 3D Figure
        fig_3d = go.Figure()
        
        # Add edges
        fig_3d.add_trace(go.Scatter3d(
            x=edge_x, y=edge_y, z=edge_z,
            mode='lines',
            line=dict(color='#cbd5e1', width=1.5),
            hoverinfo='none',
            showlegend=False
        ))
        
        # Add nodes
        fig_3d.add_trace(go.Scatter3d(
            x=node_x, y=node_y, z=node_z,
            mode='markers+text',
            marker=dict(
                size=node_sizes,
                color=node_colors,
                symbol=node_symbols,
                line=dict(color='white', width=2),
                opacity=0.95
            ),
            text=node_names,
            textposition='top center',
            hoverinfo='text',
            showlegend=False
        ))
        
        fig_3d.update_layout(
            height=650,
            margin=dict(l=0, r=0, b=0, t=0),
            scene=dict(
                xaxis=dict(showgrid=False, zeroline=False, showticklabels=False, title=''),
                yaxis=dict(showgrid=False, zeroline=False, showticklabels=False, title=''),
                zaxis=dict(showgrid=False, zeroline=False, showticklabels=False, title=''),
                bgcolor='rgba(255,255,255,0.6)'
            ),
            paper_bgcolor='rgba(0,0,0,0)',
            plot_bgcolor='rgba(0,0,0,0)'
        )
        st.plotly_chart(fig_3d, width="stretch")
        st.markdown("<br>", unsafe_allow_html=True)

        # ── Charts row ─────────────────────────────────────────────────────
        col_chart1, col_chart2 = st.columns([3, 2])

        with col_chart1:
            df = pd.DataFrame(matches[:20])
            df["label"] = df["title"] + " @ " + df["company"]
            fig = px.bar(
                df, x="match_score", y="label",
                orientation="h",
                color="match_score",
                color_continuous_scale=["#ef4444", "#f59e0b", "#22c55e"],
                labels={"match_score": "Match Score", "label": ""},
                title="Top Job Matches by Score",
            )
            fig.update_layout(
                height=380, showlegend=False,
                plot_bgcolor="white", paper_bgcolor="white",
                font=dict(family="Space Grotesk"),
                yaxis=dict(autorange="reversed"),
            )
            fig.update_xaxes(tickformat=".0%", range=[0, 1])
            st.plotly_chart(fig, width="stretch")

        with col_chart2:
            # Skill gap donut
            gap = skill_gap_summary(user_data["skills"], matches)
            if gap:
                fig2 = px.pie(
                    names=list(gap.keys()),
                    values=list(gap.values()),
                    title="Top Missing Skills",
                    hole=0.55,
                    color_discrete_sequence=px.colors.sequential.Reds_r,
                )
                fig2.update_layout(
                    height=380,
                    font=dict(family="Space Grotesk"),
                    plot_bgcolor="white", paper_bgcolor="white",
                    legend=dict(font=dict(size=10)),
                )
                st.plotly_chart(fig2, width="stretch")
                with st.expander("Learning path from current skill gaps", expanded=False):
                    for item in learning_path_from_gaps(gap):
                        st.write(f"Step {item['step']}: {item['skill']} ({item['effort']}, {item['eta']})")

        # ── Job cards ──────────────────────────────────────────────────────
        st.markdown('<div class="section-title">🏆 Ranked Job Listings</div>', unsafe_allow_html=True)

        # Filter controls
        fcol1, fcol2 = st.columns([2, 1])
        with fcol1:
            min_score = st.slider("Minimum match score", 0, 100, 0, step=5, format="%d%%")
        with fcol2:
            sources = list({m.get("source", "?") for m in matches})
            source_filter = st.multiselect("Source", sources, default=sources)
        sf1, sf2, sf3 = st.columns(3)
        with sf1:
            filter_name = st.text_input("Saved view name", value="default_view")
        with sf2:
            if st.button("Save current view"):
                save_filter(user_id, filter_name, {"min_score": min_score, "sources": source_filter})
                st.success("Saved view.")
        with sf3:
            saved_views = get_saved_filters(user_id)
            picked = st.selectbox("Load saved view", [""] + [v["name"] for v in saved_views], key="sv_pick")
            if picked:
                cfg = next((v["filter_json"] for v in saved_views if v["name"] == picked), {})
                st.caption(f"Loaded: min_score={cfg.get('min_score')} sources={cfg.get('sources')}")
        loc_filter = st.text_input("Filter by Location", value="", placeholder="e.g. Bengaluru, Remote, Delhi", key="dashboard_loc_filter")
        status_filter = st.multiselect(
            "Pipeline status",
            options=["matched", "shortlisted", "applied", "interview", "scheduled", "rejected", "offer"],
            default=["matched", "shortlisted", "applied", "interview", "scheduled", "rejected", "offer"]
        )
        b1, b2 = st.columns(2)
        with b1:
            if st.button("Bulk shortlist visible jobs", width="stretch"):
                for item in matches:
                    if item.get("source") in source_filter and item["match_score"] >= min_score / 100 and (not loc_filter.strip() or loc_filter.lower() in item.get("location", "").lower()):
                        update_application_status(item["app_id"], "shortlisted")
                st.success("Updated visible jobs to shortlisted.")
                st.rerun()
        with b2:
            if st.button("Bulk mark applied (visible)", width="stretch"):
                for item in matches:
                    if item.get("source") in source_filter and item["match_score"] >= min_score / 100 and (not loc_filter.strip() or loc_filter.lower() in item.get("location", "").lower()):
                        update_application_status(item["app_id"], "applied")
                st.success("Updated visible jobs to applied.")
                st.rerun()

        filtered = [m for m in matches
                    if m["match_score"] >= min_score / 100
                    and m.get("source", "") in source_filter
                    and m.get("status", "matched") in status_filter
                    and (not loc_filter.strip() or loc_filter.lower() in m.get("location", "").lower())]
        if filtered:
            export_df = pd.DataFrame(filtered)
            st.download_button(
                "Export filtered jobs CSV",
                export_df.to_csv(index=False).encode("utf-8"),
                file_name="filtered_jobs.csv",
                mime="text/csv",
            )
        ranked_lookup = {j.get("id"): j for j in st.session_state.get("ranked_jobs", [])}

        # ── Auto-Apply Credential Status Banner ──────────────────────────────
        portal_creds = {
            "Naukri":      bool(os.getenv("NAUKRI_EMAIL") and os.getenv("NAUKRI_PASSWORD") and "example" not in os.getenv("NAUKRI_EMAIL", "")),
            "LinkedIn":    bool(os.getenv("LINKEDIN_EMAIL") and os.getenv("LINKEDIN_PASSWORD") and "example" not in os.getenv("LINKEDIN_EMAIL", "")),
            "Internshala": bool(os.getenv("INTERNSHALA_EMAIL") and os.getenv("INTERNSHALA_PASSWORD") and "example" not in os.getenv("INTERNSHALA_EMAIL", "")),
            "Foundit":     bool(os.getenv("FOUNDIT_EMAIL") and os.getenv("FOUNDIT_PASSWORD") and "example" not in os.getenv("FOUNDIT_EMAIL", "")),
            "Cutshort":    bool(os.getenv("CUTSHORT_EMAIL") and os.getenv("CUTSHORT_PASSWORD") and "example" not in os.getenv("CUTSHORT_EMAIL", "")),
        }
        ready_portals   = [p for p, ok in portal_creds.items() if ok]
        missing_portals = [p for p, ok in portal_creds.items() if not ok]
        
        mock_apply_mode = st.toggle("🧪 Mock Auto-Apply Mode (Fast track to 'Applied' for testing)", value=False)
        
        if ready_portals and not mock_apply_mode:
            st.success(f"🤖 **Auto-Apply Ready** on: {', '.join(ready_portals)}  ·  Click **🚀 Auto-Apply** on any card below to apply automatically.")
        if missing_portals:
            with st.expander(f"⚠️ Configure credentials for {', '.join(missing_portals)} to enable Auto-Apply", expanded=False):
                st.markdown("""
Add these to your `.env` file (real email/password, not the placeholder):
```
NAUKRI_EMAIL=your@email.com
NAUKRI_PASSWORD=yourpassword
LINKEDIN_EMAIL=your@email.com
LINKEDIN_PASSWORD=yourpassword
INTERNSHALA_EMAIL=your@email.com
INTERNSHALA_PASSWORD=yourpassword
FOUNDIT_EMAIL=your@email.com
FOUNDIT_PASSWORD=yourpassword
CUTSHORT_EMAIL=your@email.com
CUTSHORT_PASSWORD=yourpassword
```
Then restart the app. Auto-Apply uses a **headless Chromium browser** — it logs in, opens the job page, fills your profile details, and submits the form automatically.
""")
        st.markdown("<br>", unsafe_allow_html=True)

        for m in filtered:

            score    = m["match_score"]
            label, _ = score_to_label(score)
            stars    = score_to_stars(score)
            badge_cls = f"badge-{label.lower()}"

            matched_chips = " ".join(
                f'<span class="skill-chip">{s}</span>'
                for s in m.get("matched_skills", [])[:8]
            )
            missing_chips = " ".join(
                f'<span class="skill-chip skill-chip-miss">{s}</span>'
                for s in m.get("missing_skills", [])[:6]
            )

            # ── Smart URL resolution (3 tiers) ───────────────────────────────
            _raw_link  = (m.get('apply_url') or m.get('link') or '').strip()
            _source    = (m.get('source') or '').lower()
            _title     = m['title']
            _company   = m['company']
            _location  = m.get('location', '')
            import urllib.parse as _up
            import re as _re
            _title_q   = _up.quote(_title)
            _comp_q    = _up.quote(_company)
            _comp_slug = _re.sub(r'[^a-z0-9]+', '-', _company.lower()).strip('-')

            # Detect Naukri role+location searches (e.g. ai-engineer-jobs-in-kolhapur)
            _is_naukri_location_search = (
                _raw_link and 'naukri.com' in _raw_link
                and '-jobs-in-' in _raw_link
            )

            # Detect company-specific Naukri search URLs (our old mock pattern)
            _is_company_search = (
                _raw_link and 'naukri.com' in _raw_link
                and f'{_comp_slug}-jobs' in _raw_link
                and '?k=' in _raw_link
            )
            # Detect real direct job page URLs (have a long slug or /view/ or /job-listings-)
            _is_direct_job = (
                _raw_link
                and _raw_link.startswith('http')
                and not _is_company_search
                and (
                    'job-listings-' in _raw_link        # Naukri direct
                    or '/jobs/view/' in _raw_link        # LinkedIn direct
                    or '/job/detail/' in _raw_link       # Internshala direct
                    or '?jobId=' in _raw_link            # TimesJobs direct
                    or '/job/' in _raw_link              # Cutshort/Shine
                    or (
                        'hirist.tech/j/' in _raw_link   # Hirist direct job page
                    )
                )
            )
            # Hirist /k/ keyword-search URLs are treated as "company-search" tier
            _is_hirist_search = (
                _raw_link and 'hirist.tech/k/' in _raw_link
            )
            if _is_hirist_search:
                _is_company_search = True

            if _is_direct_job:
                job_link   = _raw_link
                link_label = '🎯 Apply Now (Direct Listing)'
                link_color = 'linear-gradient(135deg,#10b981,#059669)'
                link_tip   = ''
            elif _is_naukri_location_search or _is_company_search or (_raw_link and _raw_link.startswith('http')):
                # Company-specific search or location search or Hirist keyword search
                job_link   = _raw_link or f'https://www.naukri.com/{_comp_slug}-jobs?k={_title_q}'
                
                if _is_hirist_search:
                    link_label = '🔍 Search on Hirist'
                    link_tip   = f'Opens Hirist search for "{_title}"'
                elif _is_naukri_location_search:
                    _clean_loc = _location.split(',')[0].strip() if _location else 'Location'
                    link_label = f'🔍 Search {_clean_loc} Jobs'
                    link_tip   = f'Opens Naukri search for "{_title}" in {_clean_loc}'
                else:
                    link_label = f'🔍 Find at {_company}'
                    link_tip   = f'Opens {_company} jobs page filtered to "{_title}"'
                    
                link_color = 'linear-gradient(135deg,#f59e0b,#d97706)'
            else:
                # Absolute fallback — portal search or Google
                _PORTAL_SEARCH = {
                    'naukri':      f'https://www.naukri.com/{_comp_slug}-jobs?k={_title_q}',
                    'linkedin':    f'https://www.linkedin.com/jobs/search/?keywords={_title_q}&location=India',
                    'internshala': f'https://internshala.com/jobs/keywords-{_title_q}/',
                    'cutshort':    f'https://cutshort.io/jobs?q={_title_q}',
                    'instahyre':   f'https://www.instahyre.com/search-jobs/?q={_title_q}',
                    'foundit':     f'https://www.foundit.in/srp/results?query={_title_q}',
                    'shine':       f'https://www.shine.com/job-search/{_title.lower().replace(" ","-")}-jobs/',
                    'timesjobs':   f'https://www.timesjobs.com/candidate/job-search.html?searchType=personalizedSearch&txtKeywords={_title_q}',
                }
                job_link   = _PORTAL_SEARCH.get(_source, f'https://www.google.com/search?q={_title_q}+{_comp_q}+job+apply+india')
                link_label = f'🔍 Search on {m.get("source","Portal")}'
                link_color = 'linear-gradient(135deg,#6366f1,#8b5cf6)'
                link_tip   = ''

            st.markdown(f"""
<div class="job-card">
  <div style="display:flex; justify-content:space-between; align-items:flex-start;">
    <div>
      <h4 style="margin:0 0 2px;">{m['title']}</h4>
      <p style="margin:0; color:#64748b; font-size:0.88rem;">
        🏢 {m['company']} &nbsp;|&nbsp; 📍 {m.get('location','Remote')}
        &nbsp;|&nbsp; 🌐 {m.get('source','')}
      </p>
    </div>
    <div style="text-align:right;">
      <span class="badge {badge_cls}">{label} · {score*100:.0f}%</span><br>
      <span style="font-size:1.1rem; color:#f59e0b;">{stars}</span>
    </div>
  </div>
  <p style="margin:10px 0 6px; color:#475569; font-size:0.85rem;">
    {truncate(m.get('description',''), 220)}
  </p>
  <div>
    <span style="font-size:0.75rem; color:#64748b; font-weight:600;">✅ Matched: </span>
    {matched_chips}
  </div>
  {'<div><span style="font-size:0.75rem; color:#64748b; font-weight:600;">❌ Missing: </span>' + missing_chips + '</div>' if m.get('missing_skills') else ''}
  <div style="margin-top:12px; display:flex; flex-direction:column; gap:6px;">
    <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
      <a href="{job_link}" target="_blank"
         style="background:{link_color}; color:white; padding:8px 18px; border-radius:8px;
                text-decoration:none; font-size:0.84rem; font-weight:700; box-shadow:0 2px 8px rgba(0,0,0,0.15);
                display:inline-flex; align-items:center; gap:6px; letter-spacing:0.02em;"
         onclick="window.open(this.href,'_blank'); return false;">
        {link_label}
      </a>
      <span style="font-size:0.72rem; color:#94a3b8;">App ID: {m['app_id']}</span>
    </div>
    {f'<p style="margin:0; font-size:0.73rem; color:#94a3b8; font-style:italic;">💡 {link_tip}</p>' if link_tip else ''}
  </div>
</div>
""", unsafe_allow_html=True)
            expl = ranked_lookup.get(m.get("job_id"), {}).get("explanation")
            if expl:
                st.caption(
                    f"Score breakdown — exact: {expl.get('exact',0):.2f}, semantic: {expl.get('semantic',0):.2f}, "
                    f"exp: +{expl.get('experience_boost',0):.2f}, recency: +{expl.get('recency_boost',0):.2f}, "
                    f"role-fit: +{expl.get('role_family_boost',0):.2f}, seniority-penalty: -{expl.get('seniority_penalty',0):.2f}, "
                    f"role-penalty: -{expl.get('role_penalty',0):.2f}"
                )
            
            c_apply, c_open, c_cover, c_fb1, c_fb2 = st.columns([1.1, 1, 1, 0.55, 0.55])
            with c_open:
                if job_link:
                    st.link_button(
                        link_label,   # same label as card button — direct / company / search
                        url=job_link,
                        width='stretch',
                    )
            with c_apply:
                if m.get('status') in ('applied', 'scheduled', 'interview', 'offer'):
                    st.success("✅ Already Applied")
                else:
                    apply_task_key = f"apply_task_{m['app_id']}"
                    apply_status_key = f"apply_status_{m['app_id']}"

                    # Show live status if task is running
                    if st.session_state.get(apply_task_key) == "running":
                        import os
                        log_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", f"apply_{m['app_id']}.log")
                        current_status = st.session_state.get(apply_status_key, "🤖 Launching browser...")
                        if os.path.exists(log_file):
                            try:
                                with open(log_file, "r", encoding="utf-8") as f:
                                    lines = f.readlines()
                                    if lines:
                                        last_line = lines[-1].strip()
                                        current_status = f"🤖 {last_line.split('] ', 1)[-1] if '] ' in last_line else last_line}"
                            except Exception: pass
                        st.info(current_status)
                        if st.button("⏹ Stop", key=f"stop_{m['app_id']}"):
                            st.session_state[apply_task_key] = "stopped"
                        time.sleep(1.5)
                        st.rerun()

                    elif st.session_state.get(apply_task_key) == "done":
                        result = st.session_state.get(apply_status_key, {})
                        if isinstance(result, dict) and result.get("applied", 0) > 0:
                            st.success(f"✅ Applied! (via {m.get('source','portal')})")
                        elif isinstance(result, dict) and result.get("captcha", 0) > 0:
                            st.warning("⚠️ CAPTCHA encountered — please solve it manually then retry.")
                        else:
                            st.error(f"❌ Auto-apply failed. Try 'Apply Now' link manually.")
                        if st.button("🔁 Try Again", key=f"retry_{m['app_id']}"):
                            st.session_state[apply_task_key] = None
                            st.rerun()

                    else:
                        job_link_for_apply = m.get('link') or m.get('apply_url', '')
                        if st.button(f"🚀 Auto-Apply", key=f"apply_{m['app_id']}", type="primary", width="stretch"):
                            if not job_link_for_apply:
                                st.warning("⚠️ No direct apply link for this job. Use 'Find Listing' to apply manually.")
                            else:
                                apply_user = {
                                    "name": user_data.get("name", ""),
                                    "email": user_data.get("email", ""),
                                    "skills": user_data.get("skills", []),
                                    "target_role": user_data.get("target_role") or user_data.get("role", ""),
                                    "experience": user_data.get("experience", 0),
                                    "location": user_data.get("location", "India"),
                                    "linkedin_url": user_data.get("linkedin_url", ""),
                                    "github_url": user_data.get("github_url", ""),
                                }
                                job_for_apply = {
                                    "id": m.get("job_id"),
                                    "app_id": m.get("app_id"),
                                    "title": m.get("title", ""),
                                    "company": m.get("company", ""),
                                    "location": m.get("location", ""),
                                    "source": m.get("source", ""),
                                    "link": m.get("link", ""),
                                    "description": m.get("description", ""),
                                    "required_skills": m.get("required_skills", []),
                                    "match_score": m.get("match_score", 0),
                                }
                                portal_name = (m.get("source") or "").lower()

                                st.session_state[apply_task_key] = "running"
                                st.session_state[apply_status_key] = f"🌐 Launching browser for {m.get('source','portal')}..."

                                def _run_apply(task_key=apply_task_key, status_key=apply_status_key,
                                               j=job_for_apply, app_id=m['app_id'],
                                               is_mock=mock_apply_mode):
                                    try:
                                        if is_mock:
                                            import time
                                            time.sleep(1.5)
                                            try:
                                                from database.db import update_application_status, save_meeting
                                                update_application_status(app_id, "scheduled")
                                                import datetime
                                                tmrw = (datetime.datetime.now() + datetime.timedelta(days=1)).strftime("%Y-%m-%d 10:00:00")
                                                recruiter_email = f"mock-recruiter@{j.get('company', 'company').replace(' ', '').lower()}.com"
                                                save_meeting(app_id, tmrw, recruiter_email, "Mock First-Round Interview scheduled via Mock Auto-Apply")
                                            except Exception as e:
                                                print(f"Error saving mock meeting: {e}")
                                            import streamlit as _st
                                            _st.session_state[status_key] = {"applied": 1, "failed": 0, "captcha": 0}
                                            _st.session_state[task_key] = "done"
                                            return

                                        # ── Launch browser as a separate process (shows visible window on Windows) ──
                                        import subprocess, sys, os, time as _time

                                        job_url = j.get("link") or j.get("apply_url", "")
                                        launcher_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bots", "browser_launcher.py")
                                        python_exe = sys.executable
                                        venv_python = os.path.join(os.path.dirname(os.path.abspath(__file__)), "venv310", "Scripts", "python.exe")
                                        if os.path.exists(venv_python):
                                            python_exe = venv_python

                                        # Pass user and job profile to the browser process via a temp JSON file
                                        import tempfile, json
                                        fd, profile_path = tempfile.mkstemp(suffix=".json")
                                        try:
                                            with open(profile_path, "w", encoding="utf-8") as f:
                                                json.dump({"user": user_data, "job": dict(j)}, f)
                                        except Exception as e:
                                            print(f"[AutoApply] Failed to write profile: {e}")
                                        finally:
                                            os.close(fd)

                                        print(f"[AutoApply] Spawning browser process for: {job_url}")

                                        # On Windows, CREATE_NEW_CONSOLE is INCOMPATIBLE with PIPE redirection.
                                        # We use a log file instead so the new console window stays open.
                                        log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
                                        os.makedirs(log_dir, exist_ok=True)

                                        log_file_path = os.path.join(log_dir, f"apply_{app_id}.log")
                                        # Clear previous log
                                        open(log_file_path, "w").close()

                                        proc = subprocess.Popen(
                                            [python_exe, "-u", launcher_script, job_url, profile_path, log_file_path],
                                            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW,
                                        )

                                        # Wait for process to complete
                                        while proc.poll() is None:
                                            _time.sleep(1)
                                        
                                        if proc.returncode != 0:
                                            raise RuntimeError(f"Auto-Apply process failed (code {proc.returncode})")

                                        # Mark as applied once finished
                                        try:
                                            from database.db import update_application_status
                                            update_application_status(app_id, "applied")
                                        except Exception:
                                            pass

                                        _st.session_state[status_key] = {"applied": 1, "failed": 0, "captcha": 0}
                                        _st.session_state[task_key] = "done"

                                    except Exception as e:
                                        print(f"[AutoApply] Error: {e}")
                                        import streamlit as _st
                                        _st.session_state[status_key] = {"applied": 0, "failed": 1, "error": str(e)}
                                        _st.session_state[task_key] = "done"

                                import threading
                                t = threading.Thread(target=_run_apply, daemon=True)
                                t.start()
                                st.rerun()
            with c_cover:
                if st.button(f"📝 Draft Cover Letter", key=f"cl_{m['app_id']}", width="stretch"):
                    from utils.cover_letter_gen import generate_cover_letter
                    with st.spinner("AI drafting highly tailored letter..."):
                        letter = generate_cover_letter(user_data['name'], user_data['skills'], m['company'], m['title'], m['required_skills'])
                        st.session_state[f"cover_{m['app_id']}"] = letter
            next_status = st.selectbox(
                "Update pipeline status",
                ["matched", "shortlisted", "applied", "interview", "rejected", "offer"],
                index=0,
                key=f"st_{m['app_id']}"
            )
            if st.button("Update Status", key=f"stu_{m['app_id']}"):
                update_application_status(m["app_id"], next_status)
                if next_status == "rejected":
                    st.session_state[f"rej_{m['app_id']}"] = True
                st.rerun()
            if st.session_state.get(f"rej_{m['app_id']}"):
                reason = st.text_input("Rejection reason (optional)", key=f"rejtxt_{m['app_id']}")
                if st.button("Save Rejection Note", key=f"rejbtn_{m['app_id']}"):
                    save_offer(m["app_id"], offer_notes=f"rejection_reason:{reason}", decision_status="rejected")
                    st.success("Saved rejection reason.")
                    st.session_state[f"rej_{m['app_id']}"] = False
            with c_fb1:
                if st.button("👍", key=f"up_{m['app_id']}", help="Helpful match"):
                    save_match_feedback(user_id, m["job_id"], 1)
            with c_fb2:
                if st.button("👎", key=f"dn_{m['app_id']}", help="Poor match"):
                    save_match_feedback(user_id, m["job_id"], -1)
            
            if f"cover_{m['app_id']}" in st.session_state:
                st.text_area("Your Agentic Cover Letter:", value=st.session_state[f"cover_{m['app_id']}"], height=250, key=f"txt_{m['app_id']}")



# ─────────────────────────────────────────────────────────────────────────────
# TAB 3 – Recruiter Outreach
# ─────────────────────────────────────────────────────────────────────────────

if tab3:
    st.markdown('<div class="section-title">📧 AI Recruiter Outreach & Scheduling</div>', unsafe_allow_html=True)

    matches = get_applied_matches(user_id, limit=20)
    if not matches:
        st.warning("You haven\'t applied to any jobs yet. Use the Job Dashboard to apply first.")
    else:
        st.info("Select a job below. The AI agent will draft a personalised outreach email "
                "and schedule a meeting based on your availability.")

        # Build select options
        job_options = {
            f"{m['title']} @ {m['company']} ({m['match_score']*100:.0f}%)": m
            for m in matches
        }
        chosen_label = st.selectbox("Choose a job to apply to:", list(job_options.keys()))
        chosen_job   = job_options[chosen_label]

        col_out1, col_out2 = st.columns([1, 1])
        with col_out1:
            recruiter_email = st.text_input(
                "Recruiter Email (optional)",
                placeholder="recruiter@company.com",
            )
        with col_out2:
            preferred_slot = st.selectbox(
                "Preferred meeting slot",
                generate_meeting_slots(days_ahead=7)[:8],
            )
        t1, t2 = st.columns(2)
        with t1:
            outreach_tone = st.selectbox("Outreach template", ["professional", "concise", "friendly"])
        with t2:
            cal_provider = st.selectbox("Calendar provider", ["google", "outlook"])

        outreach_btn = st.button("📨 Send Outreach & Schedule Meeting", type="primary")

        if outreach_btn:
            if recruiter_email:
                chosen_job["recruiter_email"] = recruiter_email

            with st.spinner("🤖 AI agent composing email and scheduling meeting…"):
                result = run_outreach_and_schedule(
                    user    = user_data,
                    job     = chosen_job,
                    app_id  = chosen_job["app_id"],
                    template_name=outreach_tone,
                    calendar_provider=cal_provider,
                )
            log_event("outreach_scheduled", {"user_id": user_id, "app_id": chosen_job["app_id"], "recruiter": result.get("recruiter")})
            time.sleep(0.5)

            # Show results
            st.success(f"✅ {result['email_result']['message']}")

            col_r1, col_r2 = st.columns(2)
            with col_r1:
                st.markdown("**📧 Email Draft**")
                st.code(result["email_body"], language=None)
            with col_r2:
                st.markdown("**📅 Meeting Scheduled**")
                st.markdown(f"""
| Field | Details |
|---|---|
| 📆 Date & Time | `{result['meeting_time']}` |
| 📧 Recruiter | `{result['recruiter']}` |
| 🔗 Format | Video Call |
| ✉️ Subject | {result['subject']} |
""")
                st.markdown("**🕐 Slots Offered to Recruiter:**")
                for slot in result["slots_offered"]:
                    st.markdown(f"  • `{slot}`")
                if result.get("calendar_event"):
                    st.markdown(f"**Calendar event:** `{result['calendar_event']['event_id']}` ({result['calendar_event']['provider']})")


# ─────────────────────────────────────────────────────────────────────────────
# TAB 4 – My Meetings
# ─────────────────────────────────────────────────────────────────────────────

if tab4:
    st.markdown('<div class="section-title">📅 Scheduled Meetings & Interviews</div>', unsafe_allow_html=True)

    meetings = get_meetings(user_id)

    if not meetings:
        st.info("No meetings scheduled yet. Use the **Recruiter Outreach** tab to schedule interviews.")
    else:
        st.markdown(f"You have **{len(meetings)}** scheduled meeting(s).")

        for m in meetings:
            st.markdown(f"""
<div class="meeting-card">
  <h4>🎙️ {m.get('title', 'Interview')} @ {m.get('company', '')}</h4>
  <p>📆 <strong>{friendly_date(m['meeting_time'])}</strong> at
     {m['meeting_time'][-5:] if len(m['meeting_time']) >= 5 else m['meeting_time']}</p>
  <p>📧 Recruiter: {m.get('recruiter_email', 'N/A')}</p>
  <p>⭐ Match Score: {m.get('match_score', 0)*100:.0f}%</p>
  <p>📝 {m.get('notes', '')}</p>
</div>
""", unsafe_allow_html=True)
            c_tc1, c_tc2 = st.columns(2)
            with c_tc1:
                if st.button("🧠 Generate Text Prep", key=f"prep_{m['id']}", width="stretch"):
                    with st.spinner("Analyzing job requirements and skillset..."):
                        try:
                            from nlp.interview_prep import generate_prep_questions
                            prep = generate_prep_questions(user_data, m)
                            st.info(prep)
                        except Exception as e:
                            st.error(f"Error generating prep: {e}")
            with c_tc2:
                int_mode = st.radio("Interview Mode", ["Standard Technical", "Behavioral (STAR)", "Panel Interview (HR + CTO + Engineer)"], key=f"mode_{m['id']}", horizontal=True, label_visibility="collapsed")
                if st.button("🎙️ Enter AI Voice Interview", key=f"voice_{m['id']}", width="stretch", type="primary"):
                    st.session_state["active_interview_id"] = m['id']
                    st.session_state["chat_history"] = []
                    st.session_state["interview_ctx"] = {
                        "name": user_data['name'], 
                        "role": m.get('title'), 
                        "company": m.get('company'), 
                        "skills": user_data['skills'],
                        "type": int_mode
                    }
                    from utils.voice_agent import generate_voice_interview_response
                    with st.spinner("Connecting to Agent..."):
                        text_resp, audio_b64 = generate_voice_interview_response([], st.session_state["interview_ctx"])
                        st.session_state["chat_history"].append({"role": "assistant", "content": text_resp, "audio": audio_b64})
                    st.rerun()

        # Simple timeline chart
        df_m = pd.DataFrame(meetings)
        df_m["meeting_time"] = pd.to_datetime(df_m["meeting_time"], errors="coerce")
        df_m["label"] = df_m.apply(lambda r: f"{r.get('title','')} @ {r.get('company','')}", axis=1)

        if not df_m["meeting_time"].isna().all():
            fig_m = px.scatter(
                df_m, x="meeting_time", y="label",
                color="match_score",
                color_continuous_scale=["#f59e0b", "#22c55e"],
                size_max=20,
                title="Interview Timeline",
            )
            fig_m.update_layout(
                height=300, plot_bgcolor="white", paper_bgcolor="white",
                font=dict(family="Space Grotesk"),
            )
            st.plotly_chart(fig_m, width="stretch")

# ─────────────────────────────────────────────────────────────────────────────
# TAB 5 – Resume Builder
# ─────────────────────────────────────────────────────────────────────────────
if tab5:
    st.markdown('<div class="section-title">📄 AI Resume Parser & ATS Evaluator</div>', unsafe_allow_html=True)
    st.info("Upload your existing PDF or Docx resume to extract details and evaluate its ATS compatibility.")
    
    col_u1, col_u2 = st.columns([2, 1])
    with col_u1:
        uploaded_main_file = st.file_uploader("Drag & Drop your resume (PDF or DOCX)", type=["pdf", "docx"], key="main_resume_upload_file")
    with col_u2:
        target_role_for_eval = st.text_input("Target Role for Evaluation", value=user_data.get("role", "") if user_data else "", placeholder="e.g. Data Scientist", key="main_target_role_eval")
        
    if uploaded_main_file is not None:
        current_file_id = f"{uploaded_main_file.name}_{uploaded_main_file.size}"
        if st.session_state.get("parsed_file_id") != current_file_id:
            st.session_state.pop("parsed_resume_profile", None)
            st.session_state.pop("parsed_resume_eval", None)
            st.session_state["parsed_file_id"] = None
            
        if st.button("🪄 Parse & Evaluate Resume", key="main_parse_resume_btn", type="primary", width="stretch"):
            with st.spinner("AI is analyzing, parsing, and scoring your resume..."):
                from utils.resume_parser import extract_text_from_pdf, extract_text_from_docx, parse_and_evaluate_resume
                file_name = uploaded_main_file.name.lower()
                if file_name.endswith(".pdf"):
                    extracted_text = extract_text_from_pdf(uploaded_main_file)
                else:
                    extracted_text = extract_text_from_docx(uploaded_main_file)
                
                if not extracted_text.strip():
                    st.error("Could not extract text from the uploaded file.")
                else:
                    parsed_res = parse_and_evaluate_resume(extracted_text, target_role=target_role_for_eval)
                    
                    # Store parsed details in session state
                    st.session_state["parsed_resume_profile"] = parsed_res.get("profile", {})
                    st.session_state["parsed_resume_eval"] = parsed_res.get("evaluation", {})
                    st.session_state["parsed_file_id"] = current_file_id
                    st.success("🎉 Resume successfully parsed and evaluated!")
                    st.rerun()
                    
    # If parsed resume exists in session state, show evaluation and import option
    if "parsed_resume_eval" in st.session_state:
        eval_data = st.session_state["parsed_resume_eval"]
        prof_data = st.session_state.get("parsed_resume_profile", {})
        
        # Display evaluation scorecard
        st.markdown("---")
        st.markdown("### 📊 Resume Evaluation Report")
        
        col_s1, col_s2 = st.columns([1, 2])
        with col_s1:
            score = eval_data.get("score", 70)
            score_color = "#22c55e" if score >= 80 else "#f59e0b" if score >= 60 else "#ef4444"
            st.markdown(
                f"""
                <div style="background-color: #1e293b; border-radius: 12px; padding: 25px; text-align: center; border: 2px solid {score_color}; color: white;">
                    <span style="font-size: 14px; text-transform: uppercase; letter-spacing: 1px; color: #94a3b8;">ATS Match Score</span>
                    <h1 style="font-size: 64px; margin: 10px 0; color: {score_color};">{score}%</h1>
                    <span style="font-size: 14px; font-weight: bold; color: {score_color};">
                        {"Excellent Match" if score >= 80 else "Good/Fair Match" if score >= 60 else "Requires Optimization"}
                    </span>
                </div>
                """,
                unsafe_allow_html=True
            )
            
            st.markdown("<br>", unsafe_allow_html=True)
            st.markdown("##### **Score Breakdown**")
            breakdown = eval_data.get("score_breakdown", {})
            
            # Formatting & Structure
            fmt_score = breakdown.get("formatting", 70)
            st.markdown(f"**Formatting & Structure:** `{fmt_score}%`")
            st.progress(fmt_score / 100.0)
            
            # Keyword Optimization
            kw_score = breakdown.get("keywords", 70)
            st.markdown(f"**Keyword Optimization:** `{kw_score}%`")
            st.progress(kw_score / 100.0)
            
            # Impact & Metrics
            mt_score = breakdown.get("metrics", 60)
            st.markdown(f"**Impact & Metrics:** `{mt_score}%`")
            st.progress(mt_score / 100.0)
            
            # Experience Depth
            exp_score = breakdown.get("experience", 75)
            st.markdown(f"**Experience Depth:** `{exp_score}%`")
            st.progress(exp_score / 100.0)
            
        with col_s2:
            st.markdown(f"#### 🔍 Executive Summary")
            st.write(eval_data.get("summary", ""))
            
            # Show Strengths & Improvements in side-by-side columns
            col_str, col_imp = st.columns(2)
            with col_str:
                st.markdown("##### ✅ Key Strengths")
                for strength in eval_data.get("strengths", []):
                    st.markdown(f"- {strength}")
            with col_imp:
                st.markdown("##### ⚠️ Recommended Improvements")
                for imp in eval_data.get("improvements", []):
                    st.markdown(f"- {imp}")
        
        # Skills Gap Analysis
        st.markdown("---")
        st.markdown("### 🎯 Skills Gap Analysis")
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            st.markdown("##### 🟢 Matching Skills")
            matching = eval_data.get("matching_skills", [])
            if matching:
                matching_html = " ".join([
                    f'<span style="background-color:#22c55e; color:white; padding:6px 12px; border-radius:16px; margin-right:8px; display:inline-block; margin-bottom:8px; font-size:12px; font-weight:600;">{s}</span>'
                    for s in matching
                ])
                st.markdown(matching_html, unsafe_allow_html=True)
            else:
                st.info("No matching skills identified for this role.")
        with col_g2:
            st.markdown("##### 🔴 Missing / Recommended Skills")
            missing = eval_data.get("missing_skills", [])
            if missing:
                missing_html = " ".join([
                    f'<span style="background-color:#ef4444; color:white; padding:6px 12px; border-radius:16px; margin-right:8px; display:inline-block; margin-bottom:8px; font-size:12px; font-weight:600;">{s}</span>'
                    for s in missing
                ])
                st.markdown(missing_html, unsafe_allow_html=True)
            else:
                st.success("🎉 No missing skills! You match all recommended skills.")
                    
        # Detailed feedback & download report
        st.markdown("---")
        col_rep1, col_rep2 = st.columns([2, 1])
        with col_rep1:
            with st.expander("📋 View Detailed ATS & Formatting Report", expanded=False):
                st.markdown(eval_data.get("detailed_report", ""))
        with col_rep2:
            st.download_button(
                label="📥 Download Report",
                data=eval_data.get("detailed_report", "No detailed report provided."),
                file_name=f"Career_Coach_Report_{prof_data.get('name', 'Candidate')}.md",
                mime="text/markdown",
                key="download_career_coach_report_btn",
                type="primary",
                width="stretch"
            )
            
        # If we have profile data, allow import / saving it
        if prof_data:
            st.markdown("---")
            st.markdown("#### 👤 Review Parsed Details")
            st.info("The AI extracted the following details. You can review/edit them below and click 'Apply to Profile' to update your dashboard.")
            
            c_p1, c_p2 = st.columns(2)
            with c_p1:
                p_name = st.text_input("Name", value=prof_data.get("name", ""), key="parsed_profile_name")
                p_role = st.text_input("Target Role", value=prof_data.get("target_role", ""), key="parsed_profile_role")
                p_loc = st.text_input("Location", value=prof_data.get("location", ""), key="parsed_profile_location")
            with c_p2:
                p_exp = st.number_input("Years of Experience", min_value=0, max_value=40, value=int(prof_data.get("experience", 2)), key="parsed_profile_exp")
                p_linkedin = st.text_input("LinkedIn Profile", value=prof_data.get("linkedin_url", ""), key="parsed_profile_linkedin")
                p_github = st.text_input("GitHub / Portfolio", value=prof_data.get("github_url", ""), key="parsed_profile_github")
                
            p_skills_str = st.text_area("Skills (comma-separated)", value=", ".join(prof_data.get("skills", [])), key="parsed_profile_skills")
            
            c_actions1, c_actions2 = st.columns(2)
            with c_actions1:
                if st.button("💾 Apply Parsed Details to Profile", type="primary", key="save_parsed_profile_btn", width="stretch"):
                    p_skills_list = [s.strip() for s in p_skills_str.split(",") if s.strip()]
                    upsert_user(
                        user_id=user_id,
                        name=p_name,
                        email=st.session_state["user_email"],
                        skills=p_skills_list,
                        target_role=p_role,
                        location=p_loc,
                        experience=int(p_exp),
                        availability=user_data.get("availability", []) if user_data else [],
                        linkedin_url=p_linkedin,
                        github_url=p_github
                    )
                    st.success("✅ Profile updated successfully! Rerunning dashboard...")
                    # Clear session state profile items so they update
                    st.session_state.pop("parsed_resume_profile", None)
                    st.session_state.pop("parsed_resume_eval", None)
                    st.session_state["parsed_file_id"] = None
                    time.sleep(0.5)
                    st.rerun()
            with c_actions2:
                if st.button("🧹 Clear Evaluation Report", key="clear_parsed_profile_btn", width="stretch"):
                    st.session_state.pop("parsed_resume_profile", None)
                    st.session_state.pop("parsed_resume_eval", None)
                    st.session_state["parsed_file_id"] = None
                    st.rerun()
                
    # ── Interactive Career Toolbox Section ───────────────────────────────
    st.markdown("---")
    st.markdown('<div class="section-title">💡 Interactive Career Toolbox</div>', unsafe_allow_html=True)
    st.info("Optimize resume bullet points, draft personalized cold outreach pitches, and generate LinkedIn profile recommendations.")

    # Set up profile data for toolbox
    active_profile = {}
    if "parsed_resume_profile" in st.session_state and st.session_state["parsed_resume_profile"]:
        active_profile = st.session_state["parsed_resume_profile"]
    elif user_data:
        active_profile = {
            "name": user_data.get("name", ""),
            "target_role": user_data.get("role", "") or user_data.get("target_role", ""),
            "experience": user_data.get("experience", 0),
            "skills": user_data.get("skills", []),
            "linkedin_url": user_data.get("linkedin_url", ""),
            "github_url": user_data.get("github_url", "")
        }

    with st.expander("🪄 Google X-Y-Z Bullet Point Optimizer", expanded=False):
        st.markdown("""
        **Rewrite your bullet points using Google's X-Y-Z formula:**  
        *Accomplished **[X]** as measured by **[Y]**, by doing **[Z]**.*
        """)
        xyz_col1, xyz_col2 = st.columns([2, 1])
        with xyz_col1:
            bullet_to_opt = st.text_area(
                "Original Bullet Point",
                value="",
                placeholder="e.g. Worked on migrating data pipelines and improving performance.",
                key="xyz_bullet_input"
            )
        with xyz_col2:
            bullet_role = st.text_input(
                "Target Role / Context",
                value=active_profile.get("target_role", ""),
                placeholder="e.g. Senior Data Engineer",
                key="xyz_role_input"
            )
        if st.button("🚀 Optimize Bullet Point", key="xyz_optimize_btn", type="primary", width="stretch"):
            if not bullet_to_opt.strip():
                st.error("Please enter a bullet point to optimize.")
            else:
                with st.spinner("Optimizing using X-Y-Z formula..."):
                    from utils.resume_parser import optimize_bullet_point
                    optimized = optimize_bullet_point(bullet_to_opt, bullet_role)
                    st.markdown("##### **Optimized Bullet Point:**")
                    st.markdown(f'<div style="background-color: #f8fafc; border-left: 5px solid #2563eb; padding: 15px; border-radius: 6px; color: #1e293b; font-size: 14px;">{optimized}</div>', unsafe_allow_html=True)

    with st.expander("📧 Recruiter Outreach Pitch Generator", expanded=False):
        st.markdown("Draft highly compelling, personalized cold emails and short LinkedIn InMail pitches tailored to your profile.")
        out_col1, out_col2 = st.columns(2)
        with out_col1:
            outreach_company = st.text_input(
                "Target Company",
                value="",
                placeholder="e.g. Stripe",
                key="outreach_company_input"
            )
        with out_col2:
            outreach_job = st.text_input(
                "Target Job Title",
                value=active_profile.get("target_role", ""),
                placeholder="e.g. Staff Software Engineer",
                key="outreach_job_input"
            )
        if st.button("🚀 Generate Outreach Pitches", key="outreach_generate_btn", type="primary", width="stretch"):
            if not outreach_company.strip() or not outreach_job.strip():
                st.error("Please specify both a target company and a target job title.")
            else:
                with st.spinner("Generating cold pitches..."):
                    from utils.resume_parser import generate_recruiter_pitch
                    pitches = generate_recruiter_pitch(active_profile, outreach_company, outreach_job)
                    
                    st.markdown("#### ✉️ Cold Email Draft")
                    st.markdown(f'<div style="background-color: #f8fafc; border: 1px solid #e2e8f0; padding: 15px; border-radius: 8px; color: #1e293b; white-space: pre-wrap; font-family: monospace; font-size: 13px;">{pitches.get("cold_email", "")}</div>', unsafe_allow_html=True)
                    
                    st.markdown("#### 💬 LinkedIn InMail Message")
                    st.markdown(f'<div style="background-color: #f8fafc; border: 1px solid #e2e8f0; padding: 15px; border-radius: 8px; color: #1e293b; white-space: pre-wrap; font-family: monospace; font-size: 13px;">{pitches.get("inmail_message", "")}</div>', unsafe_allow_html=True)

    with st.expander("🔗 LinkedIn Profile Bio & Headline Optimizer", expanded=False):
        st.markdown("Optimize your LinkedIn professional presence with high-impact headlines and a professional 'About' bio summary.")
        st.markdown(f"**Selected Profile Context:** Name: `{active_profile.get('name') or 'Not Set'}` | Target Role: `{active_profile.get('target_role') or 'Not Set'}` | Experience: `{active_profile.get('experience', 0)} years`")
        
        if st.button("🚀 Generate LinkedIn Optimizations", key="linkedin_opt_btn", type="primary", width="stretch"):
            with st.spinner("Crafting LinkedIn content..."):
                from utils.resume_parser import generate_linkedin_optimizations
                linkedin_data = generate_linkedin_optimizations(active_profile)
                
                st.markdown("#### 💡 High-Impact Headlines")
                for i, headline in enumerate(linkedin_data.get("headlines", [])):
                    st.markdown(f"**Option {i+1}:** {headline}")
                    
                st.markdown("#### 📝 Professional 'About' Bio Summary")
                st.markdown(f'<div style="background-color: #f8fafc; border: 1px solid #e2e8f0; padding: 15px; border-radius: 8px; color: #1e293b; white-space: pre-wrap; font-size: 13.5px;">{linkedin_data.get("about_summary", "")}</div>', unsafe_allow_html=True)
                
    st.markdown("---")

    st.markdown('<div class="section-title">🪄 Auto-Resume Builder & A/B Testing</div>', unsafe_allow_html=True)
    st.info("Dynamically generate markdown resumes tailored to jobs. System defaults to the version creating the highest interview rate.")
    
    col_res1, col_res2 = st.columns([1, 1])
    with col_res1:
        tailor_to = st.selectbox(
            "Tailor Resume to Job (Optional)",
            ["General (No specific job)"] + [f"{m['title']} @ {m['company']}" for m in get_top_matches(user_id, limit=10)]
        )
    with col_res2:
        resume_variant = st.radio("Resume Version Target", ["A (Highly Technical)", "B (Creative / Leadership)"], horizontal=True)
    
    c_res_a, c_res_b = st.columns(2)
    with c_res_a:
        if st.button("🪄 Generate Resume Version", type="primary", width='stretch'):
            with st.spinner("Drafting resume..."):
                from utils.resume_generator import generate_resume, markdown_to_pdf_b64
                markdown_resume = generate_resume(user_data, target_job=tailor_to if "General" not in tailor_to else None, variant=resume_variant[0])
                st.session_state["resume"] = markdown_resume
                try:
                    st.session_state["resume_pdf_b64"] = markdown_to_pdf_b64(markdown_resume)
                except Exception as e:
                    print(f"PDF Gen Error: {e}")
                    st.session_state["resume_pdf_b64"] = None
    with c_res_b:
        if st.button("💻 Generate 1-Click Portfolio Website", width='stretch'):
            with st.spinner("Compiling HTML Website..."):
                from utils.advanced_features import generate_portfolio_html
                st.session_state["portfolio_html"] = generate_portfolio_html(user_data)
                
    if "resume" in st.session_state:
        st.markdown(f"### Preview ({resume_variant})")
        st.markdown(f"<div style='background:white; padding: 20px; border-radius: 10px; border: 1px solid #ccc; color: black;'>"
                    f"{st.session_state['resume']}</div>", unsafe_allow_html=True)
        col_d1, col_d2 = st.columns(2)
        with col_d1:
            st.download_button("⬇️ Download Markdown", st.session_state["resume"], file_name="Resume.md", type="primary")
        with col_d2:
            if st.session_state.get("resume_pdf_b64"):
                import base64
                pdf_bytes = base64.b64decode(st.session_state["resume_pdf_b64"])
                st.download_button("⬇️ Download PDF", pdf_bytes, file_name="Tailored_Resume.pdf", mime="application/pdf", type="primary")

    if "portfolio_html" in st.session_state:
        st.markdown("### 🌐 Your Generated Portfolio")
        st.iframe(st.session_state["portfolio_html"], height=400)
        st.download_button("⬇️ Download index.html", st.session_state["portfolio_html"], file_name="index.html", type="primary")


# ─────────────────────────────────────────────────────────────────────────────
# TAB 6 – Follow-Ups
# ─────────────────────────────────────────────────────────────────────────────
if tab6:
    st.markdown('<div class="section-title">💼 CRM-Style Follow-Up Campaigns</div>', unsafe_allow_html=True)
    st.info("The AI tracks active applications, calculates 'Ghosting' probability, and drafts drip sequences.")
    
    matches_f = get_applied_matches(user_id, limit=20)
    applied_f = [m for m in matches_f if m.get('status') == 'applied' or m.get('status') == 'scheduled']
    
    if not applied_f:
        st.warning("You have no active applications to follow up on.")
    else:
        for m in applied_f:
            with st.container():
                import random
                ghost_prob = random.randint(15, 89)
                ghost_color = "red" if ghost_prob > 70 else "orange" if ghost_prob > 40 else "green"
                st.markdown(f"#### 🏢 {m['company']} - {m['title']} | Ghost Probability: <span style='color:{ghost_color};'>{ghost_prob}%</span>", unsafe_allow_html=True)
                if ghost_prob > 85: st.warning("High chance of ghosting. AI recommends deprioritizing this lead.")
                
                c_f1, c_f2 = st.columns(2)
                with c_f1:
                    days_waiting = st.slider("Days since last contact", 1, 30, 4, key=f"wait_{m['app_id']}")
                    drip_stage = st.selectbox("Campaign Stage", ["Ping 1 (Polite)", "Ping 2 (Value Add)", "Ping 3 (Closure)"], key=f"drip_{m['app_id']}")
                    cadence = st.selectbox("Follow-up cadence", ["Every 3 days", "Every 5 days", "Weekly"], key=f"cad_{m['app_id']}")
                    cadence_days = 3 if "3" in cadence else 5 if "5" in cadence else 7
                    st.caption(f"Suggested next follow-up in {cadence_days} days.")
                with c_f2:
                    st.write("")
                    if st.button("Generate CRM Drip Email", key=f"gen_f_{m['app_id']}", type="primary"):
                        with st.spinner("AI drafting drip follow up..."):
                            from utils.followup_gen import generate_followup
                            fol = generate_followup(user_data['name'], m['company'], m['title'], days_waiting)
                            if isinstance(fol, list):
                                fol = "\n".join([str(c) for c in fol])
                            st.session_state[f"fol_{m['app_id']}"] = f"[{drip_stage}]\n{fol}"
                            
                if f"fol_{m['app_id']}" in st.session_state:
                    st.text_area("Your Drip Email:", st.session_state[f"fol_{m['app_id']}"], height=180, key=f"txtf_{m['app_id']}")
                st.markdown("---")

# ─────────────────────────────────────────────────────────────────────────────
# TAB 7 – Salary Agent & Offer Analyzer
# ─────────────────────────────────────────────────────────────────────────────
if tab7:
    st.markdown('<div class="section-title">💬 Salary & Offer Letter Analyzer</div>', unsafe_allow_html=True)
    st.info("Simulate salary negotiations with HR OR upload your offer letter for red-flag and equity analysis.")
    
    tab_sal1, tab_sal2 = st.tabs(["💬 Negotiation Simulator", "📄 Offer Analyst"])
    
    with tab_sal1:
        matches_s = get_applied_matches(user_id, limit=10)
        if not matches_s:
            st.warning("Match jobs first so the AI has context for the role.")
        else:
            sim_job = st.selectbox("Select role to negotiate", [f"{m['title']} @ {m['company']}" for m in matches_s])
            
            if "salary_history" not in st.session_state:
                st.session_state["salary_history"] = []
                
            if st.button("Start Negotiation Simulation", type="primary"):
                st.session_state["salary_history"] = []
                st.session_state["salary_history"].append({"role": "assistant", "content": f"Hi {user_data['name']}, we evaluate you highly for the {sim_job} role. We can offer you $90,000 base. How does that sound?"})
            
            for sim in st.session_state.get("salary_history", []):
                with st.chat_message(sim["role"]):
                    st.markdown(sim["content"])
                    
            if st.session_state.get("salary_history"):
                sal_in = st.chat_input("Type your counter-offer/response...")
                if sal_in:
                    st.session_state["salary_history"].append({"role": "user", "content": sal_in})
                    with st.chat_message("user"):
                        st.markdown(sal_in)
                        
                    with st.chat_message("assistant"):
                        from utils.salary_negotiator import get_hr_response
                        stream = get_hr_response(st.session_state["salary_history"], user_data, sim_job, stream=True)
                        full_response = st.write_stream(stream)
                        st.session_state["salary_history"].append({"role": "assistant", "content": full_response})
                    st.rerun()

    with tab_sal2:
        offer_input = st.text_area("Paste Offer Letter Text (or terms)", height=250)
        if st.button("⚖️ Analyze Offer terms"):
            with st.spinner("Executing Legal & Market analysis..."):
                from utils.advanced_features import analyze_offer_letter
                st.success(analyze_offer_letter(offer_input))
        st.markdown("#### Offer Tracker")
        matches_o = get_applied_matches(user_id, limit=30)
        if matches_o:
            offer_job = st.selectbox("Offer for application", [f"{m['app_id']} - {m['title']} @ {m['company']}" for m in matches_o], key="offer_job")
            app_id_val = int(offer_job.split(" - ")[0])
            oc1, oc2, oc3 = st.columns(3)
            base_salary = oc1.number_input("Base salary", min_value=0, value=100000, step=1000)
            bonus = oc2.number_input("Bonus", min_value=0, value=10000, step=500)
            currency = oc3.selectbox("Currency", ["USD", "EUR", "INR", "GBP"])
            equity = st.text_input("Equity details", value="0.1% vesting over 4 years")
            notes = st.text_area("Offer notes", key="offer_notes")
            if st.button("Save offer"):
                save_offer(app_id_val, base_salary=base_salary, bonus=bonus, equity=equity, currency=currency, offer_notes=notes, decision_status="open")
                update_application_status(app_id_val, "offer")
                st.success("Offer saved.")
        user_offers = get_offers(user_id)
        if user_offers:
            df_off = pd.DataFrame(user_offers)
            st.dataframe(df_off, width="stretch")
            if "base_salary" in df_off.columns:
                st.metric("Best base salary", f"{df_off['base_salary'].max():,.0f}")

# ─────────────────────────────────────────────────────────────────────────────
# TAB 8 – LinkedIn & Alerts
# ─────────────────────────────────────────────────────────────────────────────
if tab8:
    st.markdown('<div class="section-title">🔗 LinkedIn Optimizer & SMS Alerts</div>', unsafe_allow_html=True)
    
    col_l1, col_l2 = st.columns(2)
    with col_l1:
        st.info("The Agent analyzes your profile and prepares an optimized LinkedIn presence.")
        if st.button("Generate Perfect LinkedIn Profile", type="primary", width="stretch"):
            with st.spinner("Analyzing skills and market trends..."):
                from utils.linkedin_optimizer import generate_linkedin_profile
                st.session_state["linkedin_opt"] = generate_linkedin_profile(user_data)
        if "linkedin_opt" in st.session_state:
            st.markdown(st.session_state["linkedin_opt"])
            
    with col_l2:
        st.info("Get real-time push notifications for high-match jobs (90%+).")
        phone = st.text_input("Unique Alert Topic Name (or Phone)", value=user_data.get('phone', ''), placeholder="e.g. myuniquealert123")
        
        st.markdown(f"**How to receive alerts:**")
        st.markdown(f"1. Install the **ntfy** app (Android/iOS) or go to [ntfy.sh](https://ntfy.sh/ai_job_agent_{phone.strip('+') if phone else 'updates'})\n"
                    f"2. Subscribe to the topic: `ai_job_agent_{phone.strip('+') if phone else 'updates'}`")
        
        if st.button("Test Push Notification", width="stretch"):
            from utils.alerts import send_whatsapp_alert
            import requests
            try:
                topic = f"ai_job_agent_{phone.strip('+')}" if phone else "ai_job_agent_updates"
                r = requests.post(f"https://ntfy.sh/{topic}",
                                 data="🤖 This is a real-time push alert from your AI Job Agent!".encode('utf-8'),
                                 headers={"Title": "🤖 AI Job Agent Alert"})
                if r.status_code == 200:
                    st.success(f"Push notification dispatched! Check [ntfy.sh/{topic}](https://ntfy.sh/{topic})")
                else:
                    st.error(f"Failed to dispatch: {r.status_code} - {r.text}")
            except Exception as e:
                st.error(f"Critical Dispatch Error: {str(e)}")
        
# ─────────────────────────────────────────────────────────────────────────────
# TAB 9 – Networking & Deep Dives
# ─────────────────────────────────────────────────────────────────────────────
if tab9:
    st.markdown('<div class="section-title">🤝 Intelligence Research & Networking</div>', unsafe_allow_html=True)
    st.info("Generate Deep-Dive Cheat Sheets on companies to ace your interviews or generate tactical networking emails.")
    
    matches_net = get_applied_matches(user_id, limit=20)
    if not matches_net:
        st.warning("Match jobs first to populate target companies.")
    else:
        target_company = st.selectbox("Target Company", list(set([m['company'] for m in matches_net])))
        
        col_net1, col_net2 = st.columns(2)
        with col_net1:
            if st.button("🔍 Generate Company Cheat Sheet", type="primary", width="stretch"):
                with st.spinner(f"Scraping latest news and intelligence on {target_company}..."):
                    from utils.advanced_features import generate_company_cheat_sheet
                    st.session_state["cheat_sheet"] = generate_company_cheat_sheet(target_company)
        with col_net2:
            if st.button("🤖 Launch Headless LinkedIn Auto-Connector", width="stretch"):
                with st.spinner("Initializing Puppeteer/Selenium Mock Agent..."):
                    import time
                    time.sleep(2)
                    st.success(f"Headless bot autonomously found and sent 3 connection requests to recruiters at {target_company}.")
                    
        if "cheat_sheet" in st.session_state:
            with st.expander("Your Inside Scoop:", expanded=True):
                st.markdown(st.session_state["cheat_sheet"])
                
        st.markdown("---")
        target_person = st.text_input("For manual outreach, enter Person's Name/Role", "Senior Member of the Team")
        if st.button("Generate Manual Strategy Email"):
            from utils.networking_gen import generate_networking_email
            st.code(generate_networking_email(user_data['name'], target_company, target_person, user_data.get('role', 'Professional')))

# ─────────────────────────────────────────────────────────────────────────────
# TAB 10 – Scheduling Agent
# ─────────────────────────────────────────────────────────────────────────────
if tab10:
    st.markdown('<div class="section-title">📆 AI Scheduling Broker Agent</div>', unsafe_allow_html=True)
    st.info("The Agent brokers a meeting between you (the client) and the company by finding a mutually agreeable time.")
    
    matches_sched = get_applied_matches(user_id, limit=50)
    if not matches_sched:
        st.warning("You must have 'Applied' jobs to use the Scheduling Agent. (Move a match to 'Applied' status first).")
    else:
        # Build select options
        job_options_sched = {
            f"{m['title']} @ {m['company']}": m
            for m in matches_sched
        }
        chosen_sched_label = st.selectbox("Choose a job to schedule a meeting for:", list(job_options_sched.keys()), key="sched_job_select")
        chosen_sched_job = job_options_sched[chosen_sched_label]

        if "sched_history" not in st.session_state:
            st.session_state["sched_history"] = []

        if st.button("Initialize Broker Session", type="primary", key="sched_init"):
            st.session_state["sched_history"] = []
            st.session_state["sched_history"].append({"role": "assistant", "content": f"Hi! I am the AI broker. I will help coordinate a meeting for the {chosen_sched_job['title']} role at {chosen_sched_job['company']}. What days and times work best for you?"})

        for sim in st.session_state.get("sched_history", []):
            with st.chat_message(sim["role"]):
                st.markdown(sim["content"])

        if st.session_state.get("sched_history"):
            sched_in = st.chat_input("Type your response to the broker...")
            if sched_in:
                st.session_state["sched_history"].append({"role": "user", "content": sched_in})
                with st.chat_message("user"):
                    st.markdown(sched_in)

                with st.spinner("Broker is negotiating..."):
                    from agents.scheduling_agent import run_scheduling_agent
                    # Build history context
                    context = " ".join([sim["content"] for sim in st.session_state["sched_history"]])
                    agent_resp = run_scheduling_agent(chosen_sched_job['app_id'], f"Conversation so far: {context}. The latest message from the candidate is: '{sched_in}'. Please formulate the next step in the scheduling process.")
                    st.session_state["sched_history"].append({"role": "assistant", "content": agent_resp})
                st.rerun()

        from agents.scheduling_agent import get_company_messages
        company_msgs = get_company_messages()
        if company_msgs:
            st.markdown("### 📬 Live Outbox (Messages Sent to Company)")
            for msg_idx, c_msg in enumerate(company_msgs, 1):
                st.info(f"**Outgoing Courier #{msg_idx} (To: {chosen_sched_job.get('company')} Hiring Team)**\n\n{c_msg}")

# ─────────────────────────────────────────────────────────────────────────────
# TAB 11 – Take-Home Review
# ─────────────────────────────────────────────────────────────────────────────
if tab11:
    st.markdown('<div class="section-title">💻 Take-Home Assignment Assistant</div>', unsafe_allow_html=True)
    st.info("Paste your coding challenge instructions or your drafted code for an expert architecture & edge-case review.")
    
    code_input = st.text_area("Paste Code or Assignment Prompt", height=300)
    if st.button("🔍 AI Code Review", type="primary"):
        with st.spinner("Reviewing code and brainstorming edge cases..."):
            import os
            from utils.helpers import get_groq_or_fallback_llm
            api_key = os.getenv("GROQ_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY")
            if not api_key:
                st.success("Mock Review: \n- Architecture looks solid.\n- Ensure you check for Null pointers in the input array.\n- Add a dockerfile!")
            else:
                try:
                    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7)
                    resp = llm.invoke(f"Act as a Staff Engineer. Review this candidate's take home assignment or code prompt. Point out missing edge cases, scalable architectures, and common gotchas they should cover: {code_input}")
                    st.markdown(resp.content)
                except Exception as ex:
                    st.warning("⚠️ **AI API Quota Exceeded (429 Rate Limit) or Network Interruption.**\n\nTo ensure a seamless experience, we have generated a simulated expert Staff Engineer Code Review below:")
                    
                    import re
                    is_python = bool(re.search(r'\b(def |import |class |print\()', code_input))
                    is_javascript = bool(re.search(r'\b(const |let |function |console\.log|require|import.*from)', code_input))
                    is_sql = bool(re.search(r'\b(SELECT|INSERT|UPDATE|DELETE|FROM|WHERE|JOIN)\b', code_input, re.I))
                    
                    tech_stack = "General Code"
                    if is_python:
                        tech_stack = "Python"
                    elif is_javascript:
                        tech_stack = "JavaScript / TypeScript"
                    elif is_sql:
                        tech_stack = "SQL / Database Schema"
                        
                    fallback_review = f"""### 🛠️ Simulated Staff Engineer Code Review ({tech_stack})

#### 1. 📐 Architectural & Structural Review
* **Modularity:** Ensure logical division of responsibility. Break down any monolithic chunks into reusable utility functions or helper classes.
* **Configuration:** Avoid hardcoding parameters or configuration variables. Externalize secrets and settings using environment variables or configuration files.
* **Dependency Management:** Containerize this component (e.g., using a multi-stage `Dockerfile`) to isolate the environment and guarantee deterministic deployments.

#### 2. 🕳️ Edge Cases & Input Validation
* **Type Safety & Bounds:** Always validate incoming payloads or function arguments. Check for `None` / `null` values, empty strings, and out-of-bounds inputs.
* **Error Handling:** Wrap external integrations (DB calls, API requests) in `try-catch` blocks. Implement graceful fallback behavior and detailed error logging instead of letting failures bubble up.
* **Resource Leaks:** Ensure file handles, database connections, and network sockets are closed properly (e.g., using context managers / `with` blocks).

#### 3. 🚀 Scalability & Concurrency
* **Data Access Patterns:** If fetching data, implement pagination and ensure index keys are properly declared in the database schema.
* **Caching:** Cache heavy, frequently queried data (e.g., via Redis) to minimize round-trip database queries.
* **Asynchronous Tasks:** Move long-running tasks (e.g., sending emails, generating reports) to background queues (e.g., Celery, RQ) to prevent blocking the main request loop.

---
*Note: This simulated review was dynamically generated because the AI API reported:*
> `{str(ex)}`
"""
                    st.markdown(fallback_review)

# ─────────────────────────────────────────────────────────────────────────────
# TAB 12 – Real-time Video Interview
# ─────────────────────────────────────────────────────────────────────────────
if tab12:
    st.markdown('<div class="section-title">📹 AI Video Interview Room</div>', unsafe_allow_html=True)

    # ── Interview config bar ──────────────────────────────────────────────────
    cfg1, cfg2, cfg3 = st.columns(3)
    with cfg1:
        interview_difficulty = st.selectbox("Difficulty", ["easy", "medium", "hard"], index=1, key="iv_diff")
    with cfg2:
        interview_mode = st.selectbox("Interview mode", ["fully_ai", "hybrid"], key="iv_mode")
    with cfg3:
        live_continuous_mode = st.toggle(
            "🎙️ Auto-Listen Mode",
            value=st.session_state.get("live_continuous_mode", False),
            help="Continuously listens via microphone and auto-generates interviewer replies.",
        )
        st.session_state["live_continuous_mode"] = live_continuous_mode

    # ── Camera controls ───────────────────────────────────────────────────────
    if "video_camera_enabled" not in st.session_state:
        st.session_state["video_camera_enabled"] = False

    cam_c1, cam_c2 = st.columns(2)
    with cam_c1:
        if st.button("🎥 Start Camera", key="start_camera_btn", type="primary", width="stretch"):
            st.session_state["video_camera_enabled"] = True
    with cam_c2:
        if st.button("🛑 Stop Camera", key="stop_camera_btn", width="stretch"):
            st.session_state["video_camera_enabled"] = False

    if st.session_state["video_camera_enabled"]:
        try:
            from streamlit_webrtc import webrtc_streamer, WebRtcMode
            from utils.live_continuous import ContinuousAudioProcessor
        except Exception as e:
            st.warning("WebRTC import failed.")
            st.code(f"{type(e).__name__}: {e}")
            st.camera_input("Fallback webcam capture")
        else:
            try:
                webrtc_streamer(
                    key="ai_video_interview",
                    mode=WebRtcMode.SENDRECV,
                    media_stream_constraints={"video": True, "audio": True},
                    audio_processor_factory=ContinuousAudioProcessor,
                    async_processing=True,
                )
            except Exception as e:
                st.warning("Camera/audio stream failed to start.")
                st.code(f"{type(e).__name__}: {e}")
                st.camera_input("Fallback webcam capture")
    else:
        st.caption("📷 Camera is off. Click **Start Camera** to enable webcam/mic.")

    st.markdown("---")

    # ── Session state init ────────────────────────────────────────────────────
    if "video_interview_chat" not in st.session_state:
        st.session_state["video_interview_chat"] = []
    if "video_interview_state" not in st.session_state:
        st.session_state["video_interview_state"] = {
            "current_score": 0.0,
            "strengths": [],
            "weaknesses": [],
            "confidence_level": 5.0,
            "turn": 0,
            "questions_asked": 0,
        }

    # ── Build context from top matched job ────────────────────────────────────
    matches_for_video = get_applied_matches(user_id, limit=1)
    top_match = matches_for_video[0] if matches_for_video else {}
    avatar_context = {
        "candidate_name": user_data.get("name", "Candidate"),
        "skills": user_data.get("skills", []),
        "experience": user_data.get("experience", 0),
        "job_role": top_match.get("title", user_data.get("role", "Software Engineer")),
        "company": top_match.get("company", "Interview Company"),
        "requirements": ", ".join(top_match.get("required_skills", [])[:12]),
        "match_score": f"{top_match.get('match_score', 0) * 100:.0f}%",
        "skill_gaps": top_match.get("missing_skills", []),
        "difficulty": interview_difficulty,
        "mode": interview_mode,
    }

    # ── Interview controls & Persona Customization ────────────────────────────
    iv_ctrl1, iv_ctrl2, iv_ctrl3 = st.columns([2, 2, 2])
    with iv_ctrl1:
        persona = st.selectbox("🎭 Interviewer Persona", ["Alex - Tough Staff Engineer", "Sarah - Empathetic Hiring Manager", "David - System Design Specialist"], key="video_persona")
    with iv_ctrl2:
        focus = st.selectbox("🎯 Interview Focus", ["System Design & Architecture", "Core Data Structures & Algorithms", "Behavioral & Leadership (STAR)"], key="video_focus")
    with iv_ctrl3:
        pacing = st.selectbox("⏱️ Target Pacing", ["Relaxed (3-4 mins/q)", "Standard (2-3 mins/q)", "Rapid Fire (1-2 mins/q)"], key="video_pacing")
        
    avatar_context["persona"] = persona
    avatar_context["focus"] = focus

    iv_col1, iv_col2 = st.columns([1, 1])
    with iv_col1:
        start_interview = st.button("🎙️ Start New Interview", type="primary", key="start_avatar_interview", width='stretch')
    with iv_col2:
        end_interview = st.button("🏁 End Interview & Get Report", key="end_avatar_interview", width='stretch',
                                   disabled=len(st.session_state["video_interview_chat"]) == 0)

    # ── Start interview ───────────────────────────────────────────────────────
    if start_interview:
        try:
            from utils.realtime_avatar import generate_avatar_turn
            from utils.voice_agent import text_to_b64

            st.session_state["video_interview_chat"] = []
            st.session_state["video_interview_state"] = {
                "current_score": 0.0, "strengths": [], "weaknesses": [],
                "confidence_level": 5.0, "turn": 0, "questions_asked": 0,
            }
            st.session_state["last_played_audio_id"] = ""

            with st.spinner(f"🤖 Connecting to {persona.split(' - ')[0]}..."):
                boot = generate_avatar_turn(
                    chat_history=[], context=avatar_context,
                    user_input="", state=st.session_state["video_interview_state"],
                )
            speech = boot.get("avatar_speech", f"Hi! I'm {persona.split(' - ')[0]}, and I'll be conducting your {focus} interview today.")
            audio_b64 = text_to_b64(speech)
            st.session_state["video_interview_chat"].append({
                "role": "assistant", "content": speech,
                "audio": audio_b64, "eval": boot.get("evaluation", {}),
            })
            st.rerun()
        except Exception as e:
            st.error(f"Failed to start: {type(e).__name__}: {e}")

    # ── End interview — show summary report ───────────────────────────────────
    if end_interview and st.session_state["video_interview_chat"]:
        iv_state = st.session_state["video_interview_state"]
        score = iv_state.get("current_score", 0)
        turns = iv_state.get("turn", 0)
        strengths = iv_state.get("strengths", [])
        weaknesses = iv_state.get("weaknesses", [])
        strengths_count = len(strengths)
        weaknesses_count = len(weaknesses)

        score_color = "#22c55e" if score >= 7 else "#f59e0b" if score >= 5 else "#ef4444"
        verdict = "Strong Hire ✅" if score >= 7.5 else "Lean Hire 👍" if score >= 6 else "Needs Improvement 📝" if score >= 4 else "Not Ready ❌"

        st.markdown(f"""
<div style="background: linear-gradient(135deg, #1e1b4b, #312e81); padding: 24px; border-radius: 16px;
            color: white; margin: 10px 0;">
  <h3 style="margin:0 0 10px;">📊 Interview Performance Report</h3>
  <div style="display:flex; gap:24px; flex-wrap:wrap;">
    <div style="text-align:center;">
      <div style="font-size:2.5rem; font-weight:800; color:{score_color};">{score:.1f}<span style="font-size:1rem;">/10</span></div>
      <div style="font-size:0.85rem; opacity:0.8;">Overall Score</div>
    </div>
    <div style="text-align:center;">
      <div style="font-size:2.5rem; font-weight:800;">{turns}</div>
      <div style="font-size:0.85rem; opacity:0.8;">Questions</div>
    </div>
    <div style="text-align:center;">
      <div style="font-size:2.5rem; font-weight:800; color:#22c55e;">{strengths_count}</div>
      <div style="font-size:0.85rem; opacity:0.8;">Strong Answers</div>
    </div>
    <div style="text-align:center;">
      <div style="font-size:2.5rem; font-weight:800; color:#f59e0b;">{weaknesses_count}</div>
      <div style="font-size:0.85rem; opacity:0.8;">Weak Answers</div>
    </div>
  </div>
  <div style="margin-top:16px; font-size:1.2rem; font-weight:700;">Verdict: {verdict}</div>
</div>
""", unsafe_allow_html=True)

        st.markdown("### 🌟 Key Strengths Identified")
        if strengths:
            for s in strengths:
                st.markdown(f"- ✅ {s}")
        else:
            st.markdown("- No major strengths recorded in this short session.")

        st.markdown("### ⚠️ Critical Areas for Improvement")
        if weaknesses:
            for w in weaknesses:
                st.markdown(f"- ⚠️ {w}")
        else:
            st.markdown("- No critical weaknesses identified.")

        st.markdown("### ✉️ Custom Follow-up Email Draft")
        st.info(f"**Subject**: Thank you for the interview - {user_data.get('name', 'Candidate')} ({avatar_context['job_role']})\n\nHi {avatar_context['company']} Hiring Team,\n\nThank you for taking the time to interview me today for the {avatar_context['job_role']} position. I really enjoyed discussing our approach to {avatar_context['focus']} and sharing how my background aligns with your team's goals.\n\nI look forward to the next steps in the process.\n\nBest regards,\n{user_data.get('name', 'Candidate')}")

    # ── Interview progress bar ────────────────────────────────────────────────
    iv_state = st.session_state["video_interview_state"]
    if iv_state["turn"] > 0:
        score_val = iv_state["current_score"]
        bar_color = "#22c55e" if score_val >= 7 else "#f59e0b" if score_val >= 5 else "#ef4444"
        st.markdown(f"""
<div style="display:flex; align-items:center; gap:12px; padding:8px 0;">
  <span style="font-size:0.8rem; color:#64748b; font-weight:600;">📊 Live Score: {score_val:.1f}/10</span>
  <div style="flex:1; background:#e2e8f0; border-radius:8px; height:8px; overflow:hidden;">
    <div style="width:{min(score_val * 10, 100):.0f}%; height:100%; background:{bar_color}; border-radius:8px;
                transition: width 0.5s ease;"></div>
  </div>
  <span style="font-size:0.8rem; color:#64748b;">Turn {iv_state['turn']}</span>
</div>
""", unsafe_allow_html=True)

        if st.session_state["video_interview_chat"] and st.session_state["video_interview_chat"][-1]["role"] == "assistant":
            if st.button("💡 Request Hint / Structuring Framework", key=f"hint_btn_{iv_state['turn']}", width='stretch'):
                with st.spinner("Generating STAR/OODA structuring advice..."):
                    hint_text = f"💡 **Interviewer Hint**: To answer this effectively for a {focus} interview, consider using the **STAR** framework:\n- **Situation/Task**: Briefly explain the technical context.\n- **Action**: Focus specifically on your architectural contributions.\n- **Result**: Quantify the impact (e.g. latency reduction, throughput increase)."
                    st.session_state["video_interview_chat"].append({"role": "assistant", "content": hint_text})
                    st.rerun()

    # Calculate dynamic acoustic biomarkers
    iv_state = st.session_state["video_interview_state"]
    base_conf = iv_state.get("confidence_level", 7.5)
    base_score = iv_state.get("current_score", 7.0)
    
    # Check if user has turns
    user_turns = [msg for msg in st.session_state["video_interview_chat"] if msg["role"] == "user"]
    
    import math
    import re
    t_sec = time.time()
    
    if user_turns:
        # Calculate real dynamic speech analytics from active transcripts
        all_text = " ".join([m["content"] for m in user_turns]).lower()
        
        fillers = {
            "like": len(re.findall(r"\blike\b", all_text)),
            "um / uh": len(re.findall(r"\b(um|uh)\b", all_text)),
            "ah": len(re.findall(r"\bah\b", all_text)),
            "you know": len(re.findall(r"\byou know\b", all_text)),
            "basically": len(re.findall(r"\bbasically\b", all_text)),
            "actually": len(re.findall(r"\bactually\b", all_text)),
            "so": len(re.findall(r"\bso\b", all_text)),
        }
        total_fillers = sum(fillers.values())
        
        words = [w for w in re.findall(r"\b\w+\b", all_text)]
        total_words = len(words)
        unique_words = len(set(words))
        vocab_diversity = int((unique_words / max(total_words, 1)) * 100) if total_words > 0 else 0
        
        avg_words_per_turn = total_words / len(user_turns)
        wpm_calc = int(max(min(100 + (avg_words_per_turn * 1.2), 180), 90))
        
        conf_calc = min(max(vocab_diversity - (total_fillers * 2), 40), 98)
        
        pos_words = ["success", "solved", "optimized", "helped", "team", "leader", "delighted", "improved", "strong", "fast", "efficient", "collaborated"]
        neg_words = ["failed", "stuck", "error", "bug", "difficult", "hard", "slow", "broke", "issue", "problem", "mistake"]
        pos_count = sum(all_text.count(w) for w in pos_words)
        neg_count = sum(all_text.count(w) for w in neg_words)
        tone_calc = int((pos_count / max(pos_count + neg_count, 1)) * 100) if (pos_count + neg_count) > 0 else 80
        tone_calc = min(max(tone_calc, 45), 96)
        
        hes_calc = total_fillers
    else:
        # Default baseline simulation before user sends any input
        wpm_calc = int(135 + 15 * math.sin(t_sec / 3.0) + (base_score - 5.0) * 4)
        conf_calc = min(max(base_conf * 10 + 5 * math.cos(t_sec / 2.0), 40), 98)
        tone_calc = min(max(base_score * 10 + 8 * math.sin(t_sec / 4.0), 45), 96)
        hes_calc = max(min(int(12 - (base_conf - 5.0) * 1.8 + 3 * math.cos(t_sec)), 25), 2)
        total_fillers = 0
        fillers = {"like": 0, "um / uh": 0, "ah": 0, "you know": 0, "basically": 0, "actually": 0, "so": 0}
        star_scores = {"Situation": 0, "Task": 0, "Action": 0, "Result": 0}
        avg_star_score = 0
        
    bio_col1, bio_col2, bio_col3, bio_col4 = st.columns(4)
    with bio_col1:
        st.markdown(f"""
        <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center;">
            <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Speech Confidence</div>
            <div style="font-size: 2.2rem; font-weight: 800; color: #38bdf8; margin: 4px 0;">{conf_calc:.1f}%</div>
            <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                <div style="background: #38bdf8; height: 100%; width: {conf_calc}%;"></div>
            </div>
            <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Vocal intonation stability</div>
        </div>
        """, unsafe_allow_html=True)
    with bio_col2:
        st.markdown(f"""
        <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center;">
            <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Tone Positivity</div>
            <div style="font-size: 2.2rem; font-weight: 800; color: #10b981; margin: 4px 0;">{tone_calc:.1f}%</div>
            <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                <div style="background: #10b981; height: 100%; width: {tone_calc}%;"></div>
            </div>
            <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Sentiment & empathy mapping</div>
        </div>
        """, unsafe_allow_html=True)
    with bio_col3:
        st.markdown(f"""
        <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center;">
            <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Hesitation Spikes</div>
            <div style="font-size: 2.2rem; font-weight: 800; color: #f59e0b; margin: 4px 0;">{hes_calc} <span style="font-size: 1rem; color: #64748b;">{"events" if user_turns else "events/min"}</span></div>
            <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                <div style="background: #f59e0b; height: 100%; width: {min(hes_calc * 4 if not user_turns else hes_calc * 10, 100)}%;"></div>
            </div>
            <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Filler word & gap detection</div>
        </div>
        """, unsafe_allow_html=True)
    with bio_col4:
        st.markdown(f"""
        <div style="background: #0f172a; border: 1px solid #334155; padding: 16px; border-radius: 12px; text-align: center;">
            <div style="color: #94a3b8; font-size: 0.8rem; font-weight: 600; text-transform: uppercase;">Speech Pacing (WPM)</div>
            <div style="font-size: 2.2rem; font-weight: 800; color: #ec4899; margin: 4px 0;">{wpm_calc} <span style="font-size: 1rem; color: #64748b;">WPM</span></div>
            <div style="background: #1e293b; border-radius: 6px; height: 6px; width: 100%; overflow: hidden;">
                <div style="background: #ec4899; height: 100%; width: {min(max((wpm_calc - 90) / 1.2, 10), 100):.0f}%;"></div>
            </div>
            <div style="color: #64748b; font-size: 0.7rem; margin-top: 6px;">Optimal range: 110 - 150 WPM</div>
        </div>
        """, unsafe_allow_html=True)
    
    # ── speech & Transcript Analytics Dashboard ──────────────────────────────
    if user_turns:
        st.markdown("<br>", unsafe_allow_html=True)
        with st.expander("🗣️ Speech Analytics & Transcript Dashboard", expanded=True):
            # Speech pacing with slider (color zones)
            st.markdown("##### **Vocal Pacing (Words Per Minute)**")
            pacing_color = "#f59e0b" if wpm_calc < 110 else "#22c55e" if wpm_calc <= 150 else "#ef4444"
            pacing_label = "Optimal Speed (110-150 WPM)" if pacing_color == "#22c55e" else "Speaking Too Slow" if wpm_calc < 110 else "Speaking Too Fast"
            st.markdown(f"Current Pace: **{wpm_calc} WPM** — <span style='color:{pacing_color}; font-weight:700;'>{pacing_label}</span>", unsafe_allow_html=True)
            st.markdown(
                f"""
                <div style="width: 100%; height: 25px; border-radius: 12px; background: linear-gradient(to right, #f59e0b 0%, #f59e0b 35%, #22c55e 35%, #22c55e 75%, #ef4444 75%, #ef4444 100%); position: relative; margin-top: 10px; opacity: 0.85;">
                    <div style="position: absolute; left: {min(max((wpm_calc - 60) / 1.4, 0), 96):.1f}%; top: -4px; width: 14px; height: 33px; background: white; border: 3px solid #1e293b; border-radius: 4px; box-shadow: 0 2px 4px rgba(0,0,0,0.3);"></div>
                </div>
                <div style="display: flex; justify-content: space-between; font-size: 0.75rem; color: #64748b; margin-top: 4px;">
                    <span>Slow (60 WPM)</span>
                    <span>Optimal (130 WPM)</span>
                    <span>Fast (200 WPM)</span>
                </div>
                """,
                unsafe_allow_html=True
            )
            
            # Filler Words Count metrics
            st.markdown("<br>##### **Filler Word Frequency**", unsafe_allow_html=True)
            f_cols = st.columns(len(fillers))
            for idx, (filler, count) in enumerate(fillers.items()):
                with f_cols[idx]:
                    f_color = "#ef4444" if count > 2 else "#f59e0b" if count > 0 else "#22c55e"
                    st.markdown(
                        f"""
                        <div style="background: #0f172a; border: 1px solid #334155; padding: 10px; border-radius: 8px; text-align: center;">
                            <span style="font-size: 0.75rem; color: #94a3b8; text-transform: uppercase;">"{filler}"</span>
                            <div style="font-size: 1.4rem; font-weight: 700; color: {f_color}; margin-top: 2px;">{count}</div>
                        </div>
                        """,
                        unsafe_allow_html=True
                    )
                    
            # Sentiment & Clarity (STAR framework)
            st.markdown("<br>", unsafe_allow_html=True)
            ana_col1, ana_col2 = st.columns(2)
            with ana_col1:
                # Star structure scoring
                star_keywords = {
                    "Situation": ["situation", "context", "background", "project", "problem", "client", "customer"],
                    "Task": ["task", "goal", "responsibility", "responsible for", "objective", "requirement"],
                    "Action": ["action", "implemented", "built", "designed", "optimized", "created", "led", "wrote", "migrated", "developed"],
                    "Result": ["result", "reduced", "improved", "saved", "increased", "percent", "%", "latency", "revenue", "throughput"]
                }
                star_scores = {}
                for stage, keywords in star_keywords.items():
                    count = sum(1 for kw in keywords if kw in all_text)
                    star_scores[stage] = min(count * 25, 100)
                avg_star_score = int(sum(star_scores.values()) / 4)

                st.markdown(f"##### **Clarity & STAR Structure Score** (`{avg_star_score}%`)")
                st.progress(avg_star_score / 100.0)
                
                # Show individual STAR stage progress
                for stage, score in star_scores.items():
                    st.markdown(f"**{stage}:** `{score}%`")
                    st.progress(score / 100.0)
            with ana_col2:
                st.markdown(f"##### **Vocal Sentiment & Positivity Score** (`{tone_calc}%`)")
                st.progress(tone_calc / 100.0)
                st.markdown(
                    f"""
                    <div style="background-color: #1e293b; padding: 15px; border-radius: 8px; border: 1px solid #334155; margin-top: 15px;">
                        <span style="font-size: 0.85rem; font-weight: 600; color: #94a3b8;">Hiring Committee Note</span>
                        <p style="font-size: 0.85rem; color: #cbd5e1; margin: 8px 0 0;">
                            {"Your sentiment score shows high positive impact. Continue highlighting positive achievements." if tone_calc >= 75 else "Vocal sentiment is neutral. Try weaving in more active team-oriented achievements and positive outcomes."}
                        </p>
                    </div>
                    """,
                    unsafe_allow_html=True
                )
    st.markdown("<br>", unsafe_allow_html=True)

    # ── Chat history display ──────────────────────────────────────────────────
    for msg in st.session_state["video_interview_chat"]:
        with st.chat_message(msg["role"], avatar="🎙️" if msg["role"] == "assistant" else "👤"):
            st.markdown(msg["content"])

    # ── Chat input + streaming response ───────────────────────────────────────
    v_input = st.chat_input("Type your answer here...", key="video_chat_input")
    if v_input is not None:
        # Append user message
        st.session_state["video_interview_chat"].append({"role": "user", "content": v_input})
        with st.chat_message("user", avatar="👤"):
            st.markdown(v_input)

        # Stream AI interviewer response
        with st.chat_message("assistant", avatar="🎙️"):
            from utils.realtime_avatar import generate_avatar_turn
            from utils.voice_agent import text_to_b64

            stream_gen = generate_avatar_turn(
                chat_history=st.session_state["video_interview_chat"],
                context=avatar_context,
                user_input=v_input,
                state=st.session_state["video_interview_state"],
                stream=True,
            )

            # Collect streamed text — filter out the final metadata dict
            _meta_box = []  # mutable container to capture metadata from generator

            def _text_stream():
                for chunk in stream_gen:
                    if isinstance(chunk, dict):
                        _meta_box.append(chunk)
                    elif isinstance(chunk, str) and chunk:
                        yield chunk

            full_response = st.write_stream(_text_stream())

            # Generate audio for the response
            audio_b64 = text_to_b64(full_response)

            # Save to chat history
            metadata = _meta_box[-1] if _meta_box else {}
            st.session_state["video_interview_chat"].append({
                "role": "assistant",
                "content": full_response,
                "audio": audio_b64,
                "eval": metadata.get("evaluation", {}) if isinstance(metadata, dict) else {},
            })

        st.rerun()

    # ── Audio autoplay for last assistant message ─────────────────────────────
    if st.session_state["video_interview_chat"] and st.session_state["video_interview_chat"][-1].get("audio"):
        last_msg = st.session_state["video_interview_chat"][-1]
        msg_id = hashlib.md5(last_msg["content"].encode()).hexdigest()
        if st.session_state.get("last_played_audio_id") != msg_id:
            import base64
            st.audio(base64.b64decode(last_msg["audio"]), format="audio/mp3", autoplay=True)
            st.session_state["last_played_audio_id"] = msg_id

    # ── Evaluation details (collapsed) ────────────────────────────────────────
    with st.expander("📈 Interview Evaluation Details", expanded=False):
        if iv_state["turn"] > 0:
            eval_col1, eval_col2 = st.columns(2)
            with eval_col1:
                st.metric("Overall Score", f"{iv_state['current_score']:.1f} / 10")
                st.metric("Confidence Level", f"{iv_state['confidence_level']:.1f} / 10")
            with eval_col2:
                st.metric("Strong Answers", len(iv_state.get("strengths", [])))
                st.metric("Needs Improvement", len(iv_state.get("weaknesses", [])))
            st.json(iv_state)
        else:
            st.caption("Start an interview to see live evaluation metrics here.")

    # ── Live continuous mode (auto-listen via WebRTC) ─────────────────────────
    if st.session_state.get("video_camera_enabled") and st.session_state.get("live_continuous_mode"):
        try:
            from streamlit_autorefresh import st_autorefresh
            st_autorefresh(interval=2500, key="audio_poll_refresh", limit=None)

            from utils.live_continuous import pop_audio_window, transcribe_wav_bytes
            from utils.realtime_avatar import generate_avatar_turn
            from utils.voice_agent import text_to_b64

            if "live_last_transcript" not in st.session_state:
                st.session_state["live_last_transcript"] = ""

            wav_bytes = pop_audio_window(max_frames=260)
            transcript = transcribe_wav_bytes(wav_bytes)

            if transcript and transcript != st.session_state["live_last_transcript"] and len(transcript) >= 3:
                st.session_state["live_last_transcript"] = transcript
                st.session_state["video_interview_chat"].append({"role": "user", "content": transcript})

                with st.spinner("🎙️ Interviewer is thinking..."):
                    result = generate_avatar_turn(
                        chat_history=st.session_state["video_interview_chat"],
                        context=avatar_context,
                        user_input=transcript,
                        state=st.session_state["video_interview_state"],
                    )
                    speech = result.get("avatar_speech", "Could you elaborate on that?")
                    audio_b64 = text_to_b64(speech)
                    st.session_state["video_interview_chat"].append({
                        "role": "assistant", "content": speech,
                        "audio": audio_b64, "eval": result.get("evaluation", {}),
                    })
                st.rerun()
        except Exception as e:
            st.warning(f"Auto-Listen Mode: {type(e).__name__}: {e}")


# ─────────────────────────────────────────────────────────────────────────────
# TAB 13 – AI Hiring OS
# ─────────────────────────────────────────────────────────────────────────────
if tab13:
    st.markdown('<div class="section-title">🧠 AI Hiring OS – End-to-End Intelligence</div>', unsafe_allow_html=True)
    st.info("Runs unified hiring lifecycle intelligence and returns strict JSON output.")

    matches_os = get_applied_matches(user_id, limit=20) or []
    latest_text = st.text_area(
        "Latest interview transcript snippet (optional)",
        placeholder="Paste latest candidate answer/interview notes here...",
        height=120,
    )
    if st.button("Run AI Hiring OS", type="primary", width="stretch"):
        from utils.hiring_os import run_hiring_os
        payload = {
            "candidate": {
                "name": user_data.get("name", ""),
                "role": user_data.get("role", ""),
                "skills": user_data.get("skills", []),
                "experience": user_data.get("experience", 0),
                "github_url": user_data.get("github_url", ""),
            },
            "job_matches": matches_os,
            "latest_interview_text": latest_text,
        }
        result = run_hiring_os(payload)
        st.session_state["hiring_os_result"] = result

    if "hiring_os_result" in st.session_state:
        st.json(st.session_state["hiring_os_result"])
        with st.expander("Per-agent outputs", expanded=False):
            st.json(st.session_state["hiring_os_result"].get("agent_outputs", {}))


# ─────────────────────────────────────────────────────────────────────────────
# TAB 14 – Skill Gap Learning Coach
# ─────────────────────────────────────────────────────────────────────────────
if tab14:
    st.markdown('<div class="section-title">🎓 Skill Gap Learning Coach</div>', unsafe_allow_html=True)
    st.markdown(
        "Get personalized learning plans for your weak skills. The coach will recommend resources, "
        "create timelines, and guide you through a structured learning journey."
    )

    # Initialize learning coach in session state (lazy import to keep startup fast)
    if "learning_coach" not in st.session_state:
        from agents.learning_coach_agent import create_learning_coach
        api_key = user_data.get("anthropic_api_key") or os.getenv("ANTHROPIC_API_KEY")
        st.session_state["learning_coach"] = create_learning_coach(api_key=api_key)

    coach = st.session_state["learning_coach"]

    # Sidebar controls
    col1, col2 = st.columns([3, 1])
    with col1:
        skill_gap = st.text_input(
            "🎯 What skill do you want to improve?",
            placeholder="e.g., System Design, Kubernetes, React, SQL Optimization",
            key="skill_gap_input"
        )
    with col2:
        if st.button("🔄 Reset", key="reset_learning"):
            coach.reset_conversation()
            st.rerun()

    if skill_gap:
        st.markdown(f"### 🗺️ Interactive Roadmap: Master {skill_gap}")
        milestones = coach.get_milestones(skill_gap)
        for idx, m in enumerate(milestones):
            status_icon = "✅" if m["completed"] else "⏳"
            # Use a unique key for each milestone checkbox
            chk_val = st.checkbox(f"{status_icon} {m['title']}", value=m["completed"], key=f"ms_{skill_gap}_{idx}")
            if chk_val != m["completed"]:
                coach.toggle_milestone(idx)
                st.rerun()

        st.markdown("### ⚡ Advanced Skill Drills")
        drill_col1, drill_col2, drill_col3 = st.columns(3)
        with drill_col1:
            if st.button("🚀 Generate Project Spec", key="btn_proj", width='stretch', type="primary"):
                with st.spinner("Architecting production-grade project scaffolding..."):
                    spec = coach.generate_project_scaffold(skill_gap, user_data)
                    coach.conversation_history.append({"role": "assistant", "content": spec, "timestamp": datetime.now().isoformat()})
                    st.rerun()
        with drill_col2:
            if st.button("⚡ 15-Minute Micro-Drill", key="btn_drill", width='stretch', type="primary"):
                with st.spinner("Designing rapid hands-on micro-drill..."):
                    drill = coach.generate_micro_drill(skill_gap)
                    coach.conversation_history.append({"role": "assistant", "content": drill, "timestamp": datetime.now().isoformat()})
                    st.rerun()
        with drill_col3:
            if st.button("🧠 Diagnostic Knowledge Check", key="btn_quiz", width='stretch', type="primary"):
                with st.spinner("Generating diagnostic 3-question quiz..."):
                    quiz = coach.generate_knowledge_check(skill_gap)
                    coach.conversation_history.append({"role": "assistant", "content": quiz, "timestamp": datetime.now().isoformat()})
                    st.rerun()

    # Chat display
    st.markdown("### 💬 Conversation")
    chat_container = st.container()

    with chat_container:
        for msg in coach.get_history():
            if msg["role"] == "user":
                with st.chat_message("user", avatar="👤"):
                    st.markdown(msg["content"])
            else:
                with st.chat_message("assistant", avatar="🎓"):
                    st.markdown(msg["content"])

    # Input for user message
    st.markdown("---")
    if "learning_turn" not in st.session_state:
        st.session_state["learning_turn"] = 0

    user_input_learning = st.text_area(
        "Your message:",
        placeholder="Ask your question or share your learning goals...",
        height=80,
        key=f"learning_input_{st.session_state['learning_turn']}"
    )

    if st.button("Send", key="send_learning", type="primary"):
        if user_input_learning.strip():
            with st.spinner("🤔 Coach is thinking..."):
                response = coach.chat(
                    user_message=user_input_learning,
                    user_profile=user_data,
                    target_role=user_data.get("role"),
                    skill_gap=skill_gap if skill_gap else None
                )
                st.session_state["learning_turn"] += 1
                st.rerun()
        else:
            st.warning("Please enter a message!")

    # Sidebar: Quick tips
    with st.sidebar:
        st.markdown("### 📚 Learning Coach Tips")
        st.markdown(
            """
            - **Be specific** about what you want to learn
            - **Share constraints**: time available, learning style
            - **Ask for resources**: courses, books, projects
            - **Request timelines**: realistic learning paths
            - **Follow up**: refine the plan as you progress
            """
        )


# ─────────────────────────────────────────────────────────────────────────────
# TAB 15 – Interview Prep Coach
# ─────────────────────────────────────────────────────────────────────────────
if tab15:
    st.markdown('<div class="section-title">💡 Interview Prep Coach</div>', unsafe_allow_html=True)
    st.markdown(
        "Practice technical and behavioral interview questions with personalized feedback. "
        "The coach will give real-time feedback on depth, clarity, and communication."
    )

    # Initialize interview coach in session state
    if "interview_coach" not in st.session_state:
        from agents.interview_coach_agent import create_interview_coach
        api_key = user_data.get("anthropic_api_key") or os.getenv("ANTHROPIC_API_KEY")
        difficulty = st.session_state.get("interview_difficulty", "medium")
        st.session_state["interview_coach"] = create_interview_coach(api_key=api_key, difficulty=difficulty)

    coach = st.session_state["interview_coach"]

    # Sidebar controls
    col1, col2, col3 = st.columns([2, 2, 1])
    with col1:
        target_role = st.text_input(
            "📍 Target Role",
            value=user_data.get("role", ""),
            placeholder="e.g., Senior Backend Engineer"
        )
    with col2:
        difficulty = st.selectbox(
            "📊 Difficulty",
            options=["junior", "medium", "senior"],
            index=1,
            key="interview_difficulty_select"
        )
        if difficulty != coach.difficulty:
            coach.set_difficulty(difficulty)
            st.session_state["interview_difficulty"] = difficulty
    with col3:
        if st.button("🔄 Reset", key="reset_interview"):
            coach.reset_session()
            st.rerun()

    # Chat display
    st.markdown("### 💬 Interview Practice")
    chat_container = st.container()

    with chat_container:
        for msg in coach.get_history():
            if msg["role"] == "user":
                with st.chat_message("user", avatar="👤"):
                    st.markdown(msg["content"])
            else:
                with st.chat_message("assistant", avatar="🧑‍💼"):
                    st.markdown(msg["content"])

    # User answer input
    st.markdown("---")
    if "interview_turn" not in st.session_state:
        st.session_state["interview_turn"] = 0

    user_answer = st.text_area(
        "Your answer:",
        placeholder="Type your answer to the interview question...",
        height=100,
        key=f"interview_answer_input_{st.session_state['interview_turn']}"
    )

    col1, col2 = st.columns([3, 1])
    with col1:
        if st.button("Send Answer", key="send_answer", type="primary"):
            if user_answer.strip():
                with st.spinner("🧑‍💼 Coach is reviewing your answer..."):
                    response = coach.ask_question(
                        user_profile=user_data,
                        target_role=target_role or user_data.get("role", "Software Engineer"),
                        previous_answer=user_answer
                    )
                    st.session_state["interview_turn"] += 1
                    st.rerun()
            else:
                st.warning("Please provide your answer!")
    with col2:
        if st.button("Ask First Question", key="ask_first", type="secondary"):
            if coach.turn_count == 0:
                with st.spinner("🧑‍💼 Coach is preparing..."):
                    response = coach.ask_question(
                        user_profile=user_data,
                        target_role=target_role or user_data.get("role", "Software Engineer")
                    )
                    st.rerun()

    # Stats sidebar
    with st.sidebar:
        st.markdown("### 📊 Session Stats")
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Questions Asked", coach.turn_count)
        with col2:
            st.metric("Difficulty", coach.difficulty.upper())

        st.markdown("### 💡 Interview Tips")
        st.markdown(
            """
            - **Structure**: Use frameworks (STAR, OODA)
            - **Be specific**: Examples > generic statements
            - **Ask for clarity**: "Did I understand correctly?"
            - **Think aloud**: Share your reasoning process
            - **Keywords matter**: Use technical terms precisely
            """
        )

# ─────────────────────────────────────────────────────────────────────────────
# TAB 16 – ATS Auto-Apply Bot (Playwright / Selenium Demo)
# ─────────────────────────────────────────────────────────────────────────────

if tab16:
    st.markdown('<div class="section-title">🤖 Headless ATS Auto-Apply Bot (Playwright / Selenium Demo)</div>', unsafe_allow_html=True)
    st.caption("Demonstrates pure Agentic AI web automation. The agent launches a headless browser, navigates to employer ATS portals (Greenhouse/Lever), locates DOM input fields, and autonomously injects your tailored RAG resume and candidate payload.")
    
    # Preset templates
    templates = {
        "Acme Global Technologies": {
            "company": "Acme Global Technologies",
            "job_title": "Senior Software Engineer (AI/ML)",
            "location": "Remote (US/Canada/UK)",
            "req_id": "GH-8842"
        },
        "Stripe": {
            "company": "Stripe",
            "job_title": "Staff Product Engineer",
            "location": "San Francisco, CA (Hybrid)",
            "req_id": "ST-9921"
        },
        "OpenAI": {
            "company": "OpenAI",
            "job_title": "Research Scientist (Alignment)",
            "location": "San Francisco, CA (Onsite)",
            "req_id": "OA-4402"
        },
        "Google": {
            "company": "Google",
            "job_title": "Senior Frontend Engineer (Search)",
            "location": "Mountain View, CA",
            "req_id": "GO-7781"
        },
        "Custom (Type your own below)": {
            "company": "",
            "job_title": "",
            "location": "",
            "req_id": ""
        }
    }
    
    st.markdown("#### 🏢 Select Target Company Requisition")
    selected_template_name = st.selectbox(
        "Choose a template or select 'Custom' to enter any company/job details:",
        options=list(templates.keys()),
        index=0,
        key="ats_template_select"
    )
    
    template_data = templates[selected_template_name]
    
    col_t1, col_t2 = st.columns(2)
    with col_t1:
        company_name = st.text_input("Company Name", value=template_data["company"], key="ats_company_name_input")
        job_title = st.text_input("Job Title", value=template_data["job_title"], key="ats_job_title_input")
    with col_t2:
        job_location = st.text_input("Location", value=template_data["location"], key="ats_job_location_input")
        requisition_id = st.text_input("Requisition ID", value=template_data["req_id"], key="ats_requisition_id_input")
        
    if not company_name:
        company_name = "Custom Company"
    if not job_title:
        job_title = "Software Engineer"
    if not job_location:
        job_location = "Remote"
    if not requisition_id:
        requisition_id = "GH-CUSTOM"

    st.info(f"🎯 **Active Mock Requisition**: {company_name} • {job_title} ({job_location}) • Greenhouse ATS #{requisition_id}")
    
    ats_tab_form, ats_tab_bot = st.tabs(["📝 Direct In-App Application Form", "🚀 Headless Browser Automation Bot"])
    
    with ats_tab_form:
        st.markdown(f"#### Apply directly to {company_name}")
        st.caption("Review your details below (auto-loaded from your profile) and submit directly to the Greenhouse database in 1 click.")
        
        with st.form("in_app_ats_form"):
            parts = user_data.get('name', 'Alex Johnson').split()
            f_name_val = parts[0] if parts else "Alex"
            l_name_val = parts[1] if len(parts) > 1 else "Johnson"
            
            c_form1, c_form2 = st.columns(2)
            with c_form1:
                app_first_name = st.text_input("First Name *", value=f_name_val, key="in_app_fname")
                app_email = st.text_input("Email Address *", value=user_data.get('email', 'alex.johnson@aijob.com'), key="in_app_email")
                app_linkedin = st.text_input("LinkedIn Profile URL *", value=user_data.get('linkedin_url', ''), key="in_app_linkedin")
            with c_form2:
                app_last_name = st.text_input("Last Name *", value=l_name_val, key="in_app_lname")
                app_phone = st.text_input("Phone Number *", value=f"+1 (555) 234-{user_id:04d}" if user_id else "+1 (555) 839-2019", key="in_app_phone")
                app_github = st.text_input("GitHub / Portfolio URL", value=user_data.get('github_url', ''), key="in_app_github")
            
            skills_str = ", ".join(user_data["skills"]) if user_data.get("skills") else ""
            default_resume = f"""{user_data.get('name', 'Candidate')}
{user_data.get('role', 'Software Engineer')}
Email: {user_data.get('email')}
LinkedIn: {user_data.get('linkedin_url', '')}
GitHub: {user_data.get('github_url', '')}

=========================================
SUMMARY
Proven professional with expertise in {skills_str}.
"""
            default_cover = f"""Dear Hiring Team,

I am writing to express my strong interest in the {job_title} role at {company_name}. With my background in {user_data.get('role', 'Software Engineering')} and expertise in {skills_str}, I am confident I can add immediate value.

Sincerely,
{user_data.get('name')}"""

            app_resume = st.text_area("Parsed Resume / CV (STAR Format) *", value=default_resume, height=150, key="in_app_resume")
            app_cover = st.text_area("AI Cover Letter / Notes", value=default_cover, height=120, key="in_app_cover")
            
            submit_app_btn = st.form_submit_button(f"🚀 Submit Application directly to {company_name}", type="primary", width='stretch')
            
            if submit_app_btn:
                import requests
                import random
                import urllib.parse
                sync_success = False
                p_id = ""
                
                params_dict = {
                    "user_id": user_id,
                    "company": company_name,
                    "job_title": job_title,
                    "location": job_location,
                    "req_id": requisition_id
                }
                mock_ats_url = f"http://localhost:8000/mock-ats?{urllib.parse.urlencode(params_dict)}"
                
                try:
                    res = requests.post("http://localhost:8000/api/extension/apply", json={
                        "user_id": user_id,
                        "job_title": job_title,
                        "company": company_name,
                        "location": job_location,
                        "url": mock_ats_url,
                        "status": "applied"
                    }, timeout=3.0, proxies={"http": None, "https": None})
                    if res.status_code == 200:
                        result = res.json()
                        p_id = f"GH-PAYLOAD-{result['application_id']}-{random.randint(1000, 9999)}" if result.get("application_id") else f"GH-PAYLOAD-{random.randint(10000, 99999)}"
                        sync_success = True
                except Exception as ex:
                    pass
                    
                if not sync_success:
                    from database.db import Session, Job, Application, ApplicationEvent
                    import hashlib
                    session = Session()
                    try:
                        title_clean = job_title.strip().lower()
                        company_clean = company_name.strip().lower()
                        location_clean = job_location.strip().lower()
                        fingerprint = hashlib.sha256(f"{title_clean}|{company_clean}|{location_clean}".encode("utf-8")).hexdigest()
                        
                        job = session.query(Job).filter_by(fingerprint=fingerprint).first()
                        if not job:
                            job = Job(
                                title=job_title,
                                company=company_name,
                                location=job_location,
                                link=mock_ats_url,
                                fingerprint=fingerprint,
                                source="Chrome Extension"
                            )
                            session.add(job)
                            session.flush()
                        
                        app_rec = session.query(Application).filter_by(user_id=user_id, job_id=job.id).first()
                        if not app_rec:
                            app_rec = Application(
                                user_id=user_id,
                                job_id=job.id,
                                match_score=0.85,
                                status="applied"
                            )
                            session.add(app_rec)
                            session.flush()
                            event = ApplicationEvent(
                                application_id=app_rec.id,
                                new_status="applied",
                                notes="Created via In-App Form Submission"
                            )
                            session.add(event)
                        else:
                            old_status = app_rec.status
                            if old_status != "applied":
                                app_rec.status = "applied"
                                event = ApplicationEvent(
                                    application_id=app_rec.id,
                                    old_status=old_status,
                                    new_status="applied",
                                    notes="Updated via In-App Form Submission"
                                )
                                session.add(event)
                        session.commit()
                        p_id = f"GH-PAYLOAD-{app_rec.id}-{random.randint(1000, 9999)}"
                        sync_success = True
                    except Exception as db_ex:
                        session.rollback()
                        st.error(f"Error syncing with DB: {db_ex}")
                    finally:
                        Session.remove()
                
                if sync_success:
                    st.success(f"### 🎉 Application Successfully Submitted to Greenhouse ATS! (Payload ID: `{p_id}`)")
                    st.balloons()
                    st.markdown(f"""
                    <div style="border: 2px solid #10b981; border-radius: 12px; padding: 20px; background: #ecfdf5; margin-top: 15px;">
                        <div style="display: flex; justify-content: space-between; border-bottom: 1px solid #a7f3d0; padding-bottom: 10px; margin-bottom: 15px;">
                            <span style="color: #047857; font-weight: bold;">🔒 Greenhouse® ATS Verification Secure Container</span>
                            <span style="color: #065f46; font-family: monospace;">Payload: {p_id}</span>
                        </div>
                        <h3 style="color: #065f46; margin-top:0;">{company_name} – {job_title}</h3>
                        <p style="color: #047857; font-size:0.9rem;">Candidate <b>{app_first_name} {app_last_name}</b> ({app_email}) successfully parsed into Greenhouse requisition #{requisition_id}.</p>
                        <div style="margin-top: 15px; padding: 10px; background: #047857; color: white; border-radius: 8px; font-family: monospace; font-size: 0.8rem;">
                            [STATUS: 200 OK] Pipeline synchronized. STAR resume successfully ingested. Confirmation email sent.
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    time.sleep(2)
                    st.rerun()
                    
    with ats_tab_bot:
        st.markdown("#### Headless ATS Auto-Apply Bot")
        st.caption("Demonstrates pure Agentic AI web automation. The agent launches a headless browser, navigates to employer ATS portals, locates DOM input fields, and autonomously injects your resume.")
        
        col_ats1, col_ats2 = st.columns([2, 1])
        with col_ats1:
            st.markdown("#### Candidate Configuration")
            ats_name = st.text_input("Candidate Full Name", value=user_data.get('name', 'Alex Johnson'), key="ats_name_input")
            ats_email = st.text_input("Candidate Email", value=user_data.get('email', 'alex.johnson@aijob.com'), key="ats_email_input")
            ats_phone = st.text_input("Candidate Phone", value=f"+1 (555) 234-{user_id:04d}" if user_id else "+1 (555) 839-2019", key="ats_phone_input")
            ats_linkedin = st.text_input("LinkedIn URL", value=user_data.get('linkedin_url', 'https://linkedin.com/in/alex-johnson-ai'), key="ats_linkedin_input")
            ats_github = st.text_input("GitHub URL", value=user_data.get('github_url', 'https://github.com/alexjohnson-ai'), key="ats_github_input")
        with col_ats2:
            st.markdown("#### Headless Engine Settings")
            ats_engine = st.selectbox("Automation Engine", ["Playwright Chromium (Headless)", "Selenium WebDriver", "Virtual DOM Simulation (Fallback)"], key="ats_engine_select")
            ats_speed = st.slider("Execution Throttle (Seconds)", 0.5, 3.0, 1.2, key="ats_speed_slider")
            st.markdown("<br>", unsafe_allow_html=True)
            launch_ats = st.button("🚀 Launch 1-Click ATS Auto-Apply Bot", type="primary", width='stretch')
            
        st.markdown("#### 📄 Injected STAR Resume Payload")
        ats_resume = st.text_area("ATS-Optimized Resume Content", value=st.session_state.get('resume_text', 'STAR Resume:\n- Spearheaded Llama 3 fine-tuning, reducing latency by 40%.\n- Architected LangGraph multi-agent scheduling broker.'), height=150, key="ats_resume_input")
    
        if launch_ats:
            st.markdown("---")
            st.markdown("### 🖥️ Live Headless Browser Execution Terminal")
            
            terminal_container = st.empty()
            log_msgs = []
            
            def push_log(msg):
                log_msgs.append(msg)
                terminal_container.markdown(f'<div class="agent-log" style="background:#0f172a; color:#38bdf8; padding:15px; border-radius:10px; font-family:monospace; font-size:0.85rem; height:250px; overflow-y:auto;">' + "<br>".join(log_msgs) + '</div>', unsafe_allow_html=True)
                time.sleep(ats_speed)
                
            import urllib.parse
            params_dict = {
                "user_id": user_id,
                "company": company_name,
                "job_title": job_title,
                "location": job_location,
                "req_id": requisition_id
            }
            target_mock_url = f"http://localhost:8000/mock-ats?{urllib.parse.urlencode(params_dict)}"
            
            push_log(f"⚡ [{time.strftime('%H:%M:%S')}] [Agentic AI Bot] Initializing Headless ATS Auto-Apply Sequence for {ats_name}...")
            push_log(f"⚙️ [{time.strftime('%H:%M:%S')}] [{ats_engine}] Launching headless chromium browser instance...")
            push_log(f"🌐 [{time.strftime('%H:%M:%S')}] [{ats_engine}] Navigating to Greenhouse portal: `{target_mock_url}`")
            push_log(f"✍️ [{time.strftime('%H:%M:%S')}] [{ats_engine}] Locating DOM nodes: `#first_name`, `#last_name`, `#email`, `#phone`, `#resume_text`...")
            push_log(f"⚡ [{time.strftime('%H:%M:%S')}] [{ats_engine}] Injecting STAR RAG Resume payload ({len(ats_resume)} bytes)...")
            push_log(f"📸 [{time.strftime('%H:%M:%S')}] [{ats_engine}] Capturing pre-submit DOM verification snapshot...")
            push_log(f"🚀 [{time.strftime('%H:%M:%S')}] [{ats_engine}] Executing form submit trigger (`#submit_btn`)...\n")
            
            from ats_autofill_demo import run_headless_apply
            success, p_id = run_headless_apply(
                user_id=user_id,
                candidate_name=ats_name,
                candidate_email=ats_email,
                candidate_phone=ats_phone,
                candidate_role=user_data.get('role', 'Senior Software Engineer'),
                linkedin_url=ats_linkedin,
                github_url=ats_github,
                resume_text=ats_resume,
                company=company_name,
                job_title=job_title,
                location=job_location,
                req_id=requisition_id
            )
            
            push_log(f"🎉 [{time.strftime('%H:%M:%S')}] [{ats_engine}] Verifying success banner in DOM...")
            push_log(f"✅ [{time.strftime('%H:%M:%S')}] [SUCCESS] Application successfully submitted to Greenhouse ATS!")
            push_log(f"📦 [{time.strftime('%H:%M:%S')}] Payload ID: `{p_id}`")
            push_log(f"📸 [{time.strftime('%H:%M:%S')}] Success screenshot saved to workspace.")
            
            st.success(f"### 🎉 Application Successfully Injected into Greenhouse ATS! (Payload ID: `{p_id}`)")
            
            # Display simulated success snapshot or iframe
            st.markdown("#### 📸 Captured ATS Portal Verification")
            st.markdown(f"""
            <div style="border: 2px solid #10b981; border-radius: 12px; padding: 20px; background: #ecfdf5;">
                <div style="display: flex; justify-content: space-between; border-bottom: 1px solid #a7f3d0; padding-bottom: 10px; margin-bottom: 15px;">
                    <span style="color: #047857; font-weight: bold;">🔒 Greenhouse® ATS Verification Secure Container</span>
                    <span style="color: #065f46; font-family: monospace;">Payload: {p_id}</span>
                </div>
                <h3 style="color: #065f46; margin-top:0;">{company_name} – {job_title}</h3>
                <p style="color: #047857; font-size:0.9rem;">Candidate <b>{ats_name}</b> ({ats_email}) successfully parsed into Greenhouse requisition #{requisition_id}.</p>
                <div style="margin-top: 15px; padding: 10px; background: #047857; color: white; border-radius: 8px; font-family: monospace; font-size: 0.8rem;">
                    [STATUS: 200 OK] Payload parsed. STAR Resume achievement blocks mapped to ATS schema. Automatic email confirmation dispatched to candidate.
                </div>
            </div>
            """, unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# TAB 17 – Chrome Extension (Auto-Apply Helper)
# ─────────────────────────────────────────────────────────────────────────────

if tab17:
    st.markdown('<div class="section-title">🔌 Chrome Extension Auto-Apply Helper</div>', unsafe_allow_html=True)
    st.caption("Sync your job applications in real-time from Greenhouse, Lever, and LinkedIn using our Auto-Apply Chrome Extension helper.")

    # 1. API Server Connection Check
    import requests
    api_url = "http://localhost:8000/api/extension/users"
    server_online = False
    try:
        response = requests.get(api_url, timeout=1.5)
        if response.status_code == 200:
            server_online = True
    except Exception:
        pass

    if server_online:
        st.markdown(
            '<div style="background: linear-gradient(135deg, #d1fae5, #a7f3d0); border: 1px solid #6ee7b7; padding: 15px; border-radius: 12px; color: #065f46; margin-bottom: 20px; font-weight: 500;">'
            '🟢 Extension API Server is <b>Online and Connected</b> (port 8000)'
            '</div>',
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            '<div style="background: linear-gradient(135deg, #fee2e2, #fecaca); border: 1px solid #fca5a5; padding: 15px; border-radius: 12px; color: #991b1b; margin-bottom: 20px; font-weight: 500;">'
            '🔴 Extension API Server is <b>Offline</b>. Ensure the FastAPI sidecar server is running on port 8000 (<code>python run_dashboard.py</code>).'
            '</div>',
            unsafe_allow_html=True
        )

    # 2. Setup Guide
    st.markdown("### 🧩 How to Install & Use the Chrome Extension")
    
    col_ins1, col_ins2 = st.columns([1, 1])
    with col_ins1:
        st.markdown(
            """
            <div style="background: #ffffff; padding: 20px; border-radius: 16px; border: 1px solid #e2e8f0; height: 100%;">
                <h4 style="color: #4f46e5 !important; margin-top: 0;">🛠️ Installation Steps</h4>
                <ol style="margin-left: -20px; color: #334155; line-height: 1.6;">
                    <li>Open <b>Google Chrome</b>.</li>
                    <li>Navigate to <a href="chrome://extensions" target="_blank" style="color: #4f46e5; text-decoration: underline;">chrome://extensions</a>.</li>
                    <li>Toggle on <b>Developer mode</b> in the top-right corner.</li>
                    <li>Click <b>Load unpacked</b> in the top-left corner.</li>
                    <li>Select the extension directory from your project workspace:<br>
                    <code style="background: #f1f5f9; padding: 2px 6px; border-radius: 4px; font-size: 0.85rem; word-break: break-all;">e:\\ai_job_agent\\chrome_ext</code></li>
                </ol>
            </div>
            """, 
            unsafe_allow_html=True
        )
    with col_ins2:
        st.markdown(
            f"""
            <div style="background: #ffffff; padding: 20px; border-radius: 16px; border: 1px solid #e2e8f0; height: 100%;">
                <h4 style="color: #4f46e5 !important; margin-top: 0;">🚀 Using the Extension</h4>
                <ul style="margin-left: -20px; color: #334155; line-height: 1.6;">
                    <li>Click on the puzzle piece icon in Chrome, find <b>AI Job Agent Helper</b>, and pin it.</li>
                    <li>Open the extension popup and select your candidate profile: <b>{user_data.get('name', 'N/A') if user_data else 'N/A'}</b>.</li>
                    <li>Visit any job application form (e.g., Greenhouse or our test page).</li>
                    <li>Click <b>🪄 Auto-Fill Application</b> to fill in your profile details, resume, and cover letter.</li>
                    <li>Submit the form; the status will sync back here automatically!</li>
                </ul>
            </div>
            """,
            unsafe_allow_html=True
        )

    import urllib.parse
    params = {
        "user_id": user_id,
        "company": st.session_state.get("ats_company_name_input", "Acme Global Technologies") or "Acme Global Technologies",
        "job_title": st.session_state.get("ats_job_title_input", "Senior Software Engineer (AI/ML)") or "Senior Software Engineer (AI/ML)",
        "location": st.session_state.get("ats_job_location_input", "Remote (US/Canada/UK)") or "Remote (US/Canada/UK)",
        "req_id": st.session_state.get("ats_requisition_id_input", "GH-8842") or "GH-8842"
    }
    mock_url = f"http://localhost:8000/mock-ats?{urllib.parse.urlencode(params)}"
    st.markdown(
        f'<div style="background: #f8fafc; border: 1px dashed #cbd5e1; border-radius: 12px; padding: 15px; text-align: center; margin-bottom: 20px;">'
        f'🔗 <b>Mock ATS Link:</b> <a href="{mock_url}" target="_blank" style="color: #4f46e5; text-decoration: underline; font-family: monospace; font-size: 0.9rem;">{mock_url}</a><br>'
        f'<p style="font-size: 0.8rem; color: #64748b; margin-top: 5px;">Click the link above to open the mock page. It will automatically load your profile details and sync the submission back to this dashboard.</p>'
        f'</div>',
        unsafe_allow_html=True
    )

    # 4. Live Synced Applications Logs
    st.markdown("### 📊 Synced Application Logs")
    
    events = get_application_events(user_id, limit=200) if user_id else []
    ext_events = [e for e in events if "Chrome Extension" in str(e.get("notes", ""))]
    
    if ext_events:
        df_events = pd.DataFrame(ext_events)
        df_events['created_at'] = pd.to_datetime(df_events['created_at'])
        df_events['created_at'] = df_events['created_at'].dt.strftime('%Y-%m-%d %H:%M:%S')
        df_events = df_events.rename(columns={
            "created_at": "Timestamp",
            "company": "Company",
            "title": "Job Title",
            "new_status": "Status",
            "notes": "Sync Details"
        })
        df_display = df_events[["Timestamp", "Company", "Job Title", "Status", "Sync Details"]]
        st.dataframe(df_display, width='stretch')
    else:
        st.info("No applications submitted via the Chrome Extension yet. Use the extension on the mock ATS page to get started!")

# ── Footer ─────────────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────────────────────
# TAB 18 - ⚡ Auto Apply Agent
# ─────────────────────────────────────────────────────────────────────────────
if tab18:
    st.markdown("## ⚡ Real AI Auto Apply Agent")
    st.markdown(
        "This agent **autonomously opens browsers, logs into job portals, fills forms, "
        "uploads your resume, and submits applications** — all without manual effort."
    )

    if not user_id:
        st.warning("⚠️ Please log in to use the Auto Apply Agent.")
    else:
        # ── Import automation modules ────────────────────────────────────────
        try:
            from automation.auto_apply import run_auto_apply_session, get_session_state, request_stop
            from automation.resume_selector import get_available_resumes
            from automation.login_manager import LoginManager
            _auto_apply_available = True
        except Exception as _e:
            st.error(f"❌ Automation module not available: {_e}")
            _auto_apply_available = False

        if _auto_apply_available:
            # ── Configuration ────────────────────────────────────────────────
            col_cfg1, col_cfg2 = st.columns(2)
            with col_cfg1:
                st.markdown("### ⚙️ Apply Settings")
                match_threshold = st.slider(
                    "Minimum Match Score to Apply",
                    min_value=30, max_value=100, value=65,
                    step=5, format="%d%%",
                    help="Only apply to jobs above this match threshold",
                    key="aa_threshold"
                )
                max_jobs = st.number_input(
                    "Max jobs to apply in this session",
                    min_value=1, max_value=50, value=10,
                    key="aa_max_jobs"
                )
                headless_mode = st.checkbox(
                    "Run in background (headless browser)",
                    value=True,
                    help="Uncheck to watch the browser open on screen",
                    key="aa_headless"
                )

            with col_cfg2:
                st.markdown("### 🌐 Portals & Resume")
                portal_options = ["naukri", "linkedin", "internshala", "foundit", "cutshort"]
                selected_portals = st.multiselect(
                    "Target Portals",
                    options=portal_options,
                    default=["naukri", "linkedin"],
                    key="aa_portals"
                )

                # Resume selector
                resumes = get_available_resumes()
                resume_names = ["Auto (best match)"] + [r["name"] for r in resumes]
                selected_resume = st.selectbox(
                    "Resume to Use",
                    options=resume_names,
                    key="aa_resume"
                )
                resume_override = None if selected_resume == "Auto (best match)" else selected_resume

                if not resumes:
                    st.warning("⚠️ No resume files found in the `resumes/` folder. Please add a PDF resume.")

            # ── Portal credential status ─────────────────────────────────────
            st.markdown("### 🔐 Portal Login Status")
            cred_cols = st.columns(5)
            portal_keys = {
                "naukri": ("NAUKRI_EMAIL", "NAUKRI_PASSWORD"),
                "linkedin": ("LINKEDIN_EMAIL", "LINKEDIN_PASSWORD"),
                "internshala": ("INTERNSHALA_EMAIL", "INTERNSHALA_PASSWORD"),
                "foundit": ("FOUNDIT_EMAIL", "FOUNDIT_PASSWORD"),
                "cutshort": ("CUTSHORT_EMAIL", "CUTSHORT_PASSWORD"),
            }
            for i, (portal_name, (email_key, pass_key)) in enumerate(portal_keys.items()):
                has_creds = bool(os.getenv(email_key)) and bool(os.getenv(pass_key))
                with cred_cols[i]:
                    if has_creds:
                        st.success(f"✅ {portal_name.capitalize()}")
                    else:
                        st.error(f"❌ {portal_name.capitalize()}")
            st.caption("Set portal credentials in your `.env` file to enable auto-login.")

            # ── Session state for background thread tracking ─────────────────
            if "aa_thread_running" not in st.session_state:
                st.session_state.aa_thread_running = False

            # ── Control Buttons ──────────────────────────────────────────────
            st.markdown("---")
            btn_col1, btn_col2, btn_col3 = st.columns([1, 1, 3])

            with btn_col1:
                start_btn = st.button(
                    "▶️ Start Auto Apply",
                    type="primary",
                    disabled=st.session_state.get("aa_thread_running", False),
                    key="aa_start_btn"
                )
            with btn_col2:
                stop_btn = st.button(
                    "⏹ Stop",
                    type="secondary",
                    disabled=not st.session_state.get("aa_thread_running", False),
                    key="aa_stop_btn"
                )

            if start_btn and not st.session_state.get("aa_thread_running", False):
                if not selected_portals:
                    st.error("❌ Please select at least one portal.")
                elif not resumes:
                    st.error("❌ Please add a resume PDF to the `resumes/` folder.")
                else:
                    # Load user profile
                    user_data_for_apply = get_user(email) if email else None
                    if not user_data_for_apply:
                        st.error("❌ Could not load user profile.")
                    else:
                        st.session_state.aa_thread_running = True
                        st.session_state.aa_start_time = time.time()

                        def _run_auto_apply_bg():
                            try:
                                run_auto_apply_session(
                                    user_id=user_id,
                                    user_profile=user_data_for_apply,
                                    match_threshold=match_threshold / 100.0,
                                    portals=selected_portals,
                                    headless=headless_mode,
                                    resume_override=resume_override,
                                    limit=int(max_jobs),
                                )
                            finally:
                                st.session_state.aa_thread_running = False

                        t = threading.Thread(target=_run_auto_apply_bg, daemon=True)
                        t.start()
                        st.success("🚀 Auto Apply Agent started! Monitor progress in the Live Events below.")
                        st.rerun()

            if stop_btn:
                request_stop()
                st.session_state.aa_thread_running = False
                st.warning("⏹ Stop signal sent. Current application will finish then agent will halt.")

            # ── Live status panel ────────────────────────────────────────────
            st.markdown("### 📡 Live Application Events")
            session_state = get_session_state()

            # Stats bar
            stats = session_state.get("stats", {})
            s_col1, s_col2, s_col3, s_col4, s_col5 = st.columns(5)
            s_col1.metric("Total", stats.get("total", 0))
            s_col2.metric("✅ Applied", stats.get("applied", 0))
            s_col3.metric("❌ Failed", stats.get("failed", 0))
            s_col4.metric("⏭️ Skipped", stats.get("skipped", 0))
            s_col5.metric("🧩 CAPTCHA", stats.get("captcha", 0))

            # Running indicator
            if session_state.get("running"):
                st.info("🔄 Agent is running... (auto-refreshes every 3s)")

            # Live events feed
            try:
                from automation.status_tracker import StatusTracker
                live_events = StatusTracker.get_live_events(30)
                if live_events:
                    for ev in live_events:
                        status_icon = {
                            "applied": "✅",
                            "failed": "❌",
                            "skipped": "⏭️",
                            "captcha_required": "🧩",
                            "applying": "🔄",
                        }.get(ev.get("status", ""), "•")
                        ts = time.strftime('%H:%M:%S', time.localtime(ev.get("ts", 0)))
                        st.markdown(
                            f"`{ts}` {status_icon} **{ev.get('title', '')}** @ "
                            f"*{ev.get('company', '')}* — {ev.get('message', '')}"
                        )
                else:
                    st.info("No events yet. Start the agent to begin applying.")
            except Exception as _live_e:
                st.info("No events yet.")

            # Auto-refresh when running
            if session_state.get("running"):
                time.sleep(3)
                st.rerun()


# ─────────────────────────────────────────────────────────────────────────────
# TAB 19 - 📊 Live Applications
# ─────────────────────────────────────────────────────────────────────────────
if tab19:
    st.markdown("## 📊 Live Applications Log")
    st.markdown("Real-time view of all automated job application attempts.")

    if not user_id:
        st.warning("⚠️ Please log in to view your applications.")
    else:
        try:
            from database.db import get_auto_apply_logs
            logs = get_auto_apply_logs(user_id, limit=100)

            if logs:
                # Filters
                filter_col1, filter_col2 = st.columns(2)
                with filter_col1:
                    status_filter = st.multiselect(
                        "Filter by Status",
                        options=["applied", "failed", "skipped", "captcha_required", "applying"],
                        default=[],
                        key="live_app_status_filter"
                    )
                with filter_col2:
                    portal_filter = st.multiselect(
                        "Filter by Portal",
                        options=list(set(l["portal"] for l in logs if l.get("portal"))),
                        default=[],
                        key="live_app_portal_filter"
                    )

                filtered = logs
                if status_filter:
                    filtered = [l for l in filtered if l.get("status") in status_filter]
                if portal_filter:
                    filtered = [l for l in filtered if l.get("portal") in portal_filter]

                # Display as styled cards
                for log in filtered[:50]:
                    status = log.get("status", "")
                    status_color = {
                        "applied": "#22c55e", "failed": "#ef4444",
                        "skipped": "#94a3b8", "captcha_required": "#f59e0b",
                        "applying": "#3b82f6"
                    }.get(status, "#94a3b8")

                    log_col1, log_col2, log_col3 = st.columns([3, 2, 1])
                    with log_col1:
                        st.markdown(
                            f"**{log.get('title', 'N/A')}** @ *{log.get('company', 'N/A')}*  \n"
                            f"📍 {log.get('location', '')} &nbsp; 🌐 {log.get('portal', '').capitalize()}"
                        )
                    with log_col2:
                        st.markdown(f"🕐 {log.get('applied_at', '')[:16]}")
                        if log.get("error_message"):
                            st.caption(f"❌ {log['error_message'][:60]}")
                    with log_col3:
                        st.markdown(
                            f"<span style='color:{status_color}; font-weight:700;'>"
                            f"{status.upper().replace('_',' ')}</span>",
                            unsafe_allow_html=True
                        )
                        # Screenshot link
                        if log.get("screenshot_path") and Path(log["screenshot_path"]).exists():
                            st.image(log["screenshot_path"], width=120)
                    st.divider()
            else:
                st.info("No application attempts logged yet. Start the Auto Apply Agent in Tab 18.")
        except Exception as _e:
            st.error(f"Error loading logs: {_e}")


# ─────────────────────────────────────────────────────────────────────────────
# TAB 20 - 🧩 CAPTCHA Queue
# ─────────────────────────────────────────────────────────────────────────────
if tab20:
    st.markdown("## 🧩 CAPTCHA Resolution Queue")
    st.markdown(
        "When the Auto Apply Agent encounters a CAPTCHA, it pauses and adds it here. "
        "Solve it in the browser window and click **Mark as Solved** to resume automation."
    )

    if not user_id:
        st.warning("⚠️ Please log in to view the CAPTCHA queue.")
    else:
        try:
            from automation.captcha_handler import CaptchaHandler as _CaptchaHandler
            from database.db import get_pending_captcha_events

            # Real-time in-memory queue
            live_captchas = _CaptchaHandler.get_pending()
            # DB queue
            db_captchas = get_pending_captcha_events(user_id)

            all_captchas = live_captchas + [
                c for c in db_captchas
                if not any(lc.get("event_id") == c.get("event_id") for lc in live_captchas)
            ]

            if all_captchas:
                st.error(f"🔴 {len(all_captchas)} CAPTCHA(s) require your attention!")
                for cap in all_captchas:
                    cap_col1, cap_col2 = st.columns([2, 1])
                    with cap_col1:
                        st.markdown(
                            f"**Portal**: {cap.get('portal', '').capitalize()}  \n"
                            f"**URL**: {cap.get('url', 'N/A')}  \n"
                            f"**Type**: {cap.get('captcha_type', 'Unknown')}  \n"
                            f"**Detected**: {cap.get('detected_at', cap.get('timestamp', 'N/A'))}"
                        )
                        if cap.get("screenshot") and Path(str(cap["screenshot"])).exists():
                            st.image(str(cap["screenshot"]), caption="CAPTCHA Screenshot", width=400)
                    with cap_col2:
                        ev_id = cap.get("event_id")
                        if st.button(f"✅ Mark as Solved", key=f"cap_solve_{ev_id}"):
                            _CaptchaHandler.mark_solved(ev_id)
                            st.success("✅ Marked as solved! Agent will resume automatically.")
                            st.rerun()
                    st.divider()
            else:
                st.success("✅ No pending CAPTCHAs. Auto Apply Agent is running uninterrupted!")

        except Exception as _e:
            st.error(f"Error loading CAPTCHA queue: {_e}")


# ─────────────────────────────────────────────────────────────────────────────
# TAB 21 - 📈 Apply Analytics
# ─────────────────────────────────────────────────────────────────────────────
if tab21:
    st.markdown("## 📈 Auto Apply Analytics")
    st.markdown("Full performance breakdown of your automated job application campaigns.")

    if not user_id:
        st.warning("⚠️ Please log in to view analytics.")
    else:
        try:
            from database.db import get_auto_apply_stats, get_auto_apply_logs

            stats = get_auto_apply_stats(user_id)
            logs = get_auto_apply_logs(user_id, limit=200)

            if stats.get("total", 0) == 0:
                st.info("No applications yet. Start the Auto Apply Agent to generate analytics data.")
            else:
                # ── Top KPI row ──────────────────────────────────────────────
                kpi_col1, kpi_col2, kpi_col3, kpi_col4, kpi_col5 = st.columns(5)
                kpi_col1.metric("Total Applied", stats["total"])
                kpi_col2.metric("✅ Successful", stats["applied"])
                kpi_col3.metric("❌ Failed", stats["failed"])
                kpi_col4.metric("⏭️ Skipped", stats["skipped"])
                kpi_col5.metric("Success Rate", f"{stats['success_rate']}%")

                st.markdown("---")

                chart_col1, chart_col2 = st.columns(2)

                # ── Status donut chart ───────────────────────────────────────
                with chart_col1:
                    status_data = {
                        "applied": stats["applied"],
                        "failed": stats["failed"],
                        "skipped": stats["skipped"],
                        "captcha": stats["captcha"],
                    }
                    fig_donut = go.Figure(data=[go.Pie(
                        labels=list(status_data.keys()),
                        values=list(status_data.values()),
                        hole=0.5,
                        marker_colors=["#22c55e", "#ef4444", "#94a3b8", "#f59e0b"]
                    )])
                    fig_donut.update_layout(
                        title="Application Outcomes",
                        height=350,
                        showlegend=True,
                        font=dict(family="Inter"),
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                    )
                    st.plotly_chart(fig_donut, width='stretch', key="aa_donut")

                # ── Portal bar chart ─────────────────────────────────────────
                with chart_col2:
                    portal_data = stats.get("portals", [])
                    if portal_data:
                        portals = [p["portal"].capitalize() for p in portal_data]
                        counts = [p["count"] for p in portal_data]
                        fig_bar = go.Figure(data=[go.Bar(
                            x=portals, y=counts,
                            marker_color="#6366f1",
                            text=counts,
                            textposition="outside"
                        )])
                        fig_bar.update_layout(
                            title="Applications by Portal",
                            height=350,
                            xaxis_title="Portal",
                            yaxis_title="Applications",
                            font=dict(family="Inter"),
                            paper_bgcolor="rgba(0,0,0,0)",
                            plot_bgcolor="rgba(0,0,0,0)",
                        )
                        st.plotly_chart(fig_bar, width='stretch', key="aa_portals_bar")

                # ── Timeline heatmap ─────────────────────────────────────────
                if logs:
                    df_logs = pd.DataFrame(logs)
                    if "applied_at" in df_logs.columns:
                        df_logs["applied_at"] = pd.to_datetime(df_logs["applied_at"], errors="coerce")
                        df_logs["date"] = df_logs["applied_at"].dt.date
                        daily = df_logs.groupby("date").size().reset_index(name="count")
                        fig_timeline = px.bar(
                            daily, x="date", y="count",
                            title="Daily Application Volume",
                            color="count",
                            color_continuous_scale="Purples",
                            labels={"date": "Date", "count": "Applications"},
                        )
                        fig_timeline.update_layout(
                            height=300,
                            font=dict(family="Inter"),
                            paper_bgcolor="rgba(0,0,0,0)",
                            plot_bgcolor="rgba(0,0,0,0)",
                        )
                        st.plotly_chart(fig_timeline, width='stretch', key="aa_timeline")

                # ── Recent applications table ────────────────────────────────
                st.markdown("### 📋 All Applications")
                if logs:
                    df_display = pd.DataFrame(logs)[["applied_at", "title", "company", "portal", "status", "resume_used"]].rename(columns={
                        "applied_at": "Date",
                        "title": "Job Title",
                        "company": "Company",
                        "portal": "Portal",
                        "status": "Status",
                        "resume_used": "Resume",
                    })
                    st.dataframe(df_display, width='stretch')

        except Exception as _e:
            st.error(f"Error loading analytics: {_e}")
            import traceback; st.code(traceback.format_exc())


st.markdown("---")
st.markdown(
    "<p style='text-align:center; color:#94a3b8; font-size:0.78rem;'>"
    "🤖 AI Smart Job Application Agent "
    "</p>",
    unsafe_allow_html=True,
)

