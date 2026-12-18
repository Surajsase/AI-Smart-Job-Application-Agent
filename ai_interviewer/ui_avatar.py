"""
ui_avatar.py — Streamlit UI for AI Voice Interview Avatar
──────────────────────────────────────────────────────────
Premium ChatGPT-style interview interface with:
  • Animated avatar (idle / talking states)
  • Voice input via microphone (STT)
  • Voice output via pyttsx3 (TTS) with interrupt
  • Streaming LLM responses
  • Live evaluation dashboard
  • Emotion detection
  • Continuous listening mode

Run with:  streamlit run ui_avatar.py
"""

import os
import sys
import time
import base64
import threading
from pathlib import Path

# Ensure this project's directory is FIRST in sys.path (before parent)
_THIS_DIR = str(Path(__file__).parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)
# Remove parent dir if it's in sys.path (avoids importing wrong app.py)
_PARENT_DIR = str(Path(__file__).parent.parent)
if _PARENT_DIR in sys.path:
    sys.path.remove(_PARENT_DIR)

import streamlit as st

# Local modules — import from THIS project's app.py, not the parent
import importlib.util
_app_spec = importlib.util.spec_from_file_location("interview_app", Path(__file__).parent / "app.py")
_app_mod = importlib.util.module_from_spec(_app_spec)
_app_spec.loader.exec_module(_app_mod)

generate_response = _app_mod.generate_response
generate_response_stream = _app_mod.generate_response_stream
evaluate_answer = _app_mod.evaluate_answer
update_state = _app_mod.update_state
default_state = _app_mod.default_state
generate_final_evaluation = _app_mod.generate_final_evaluation


from voice.tts import speak, interrupt as tts_interrupt, is_speaking
from voice.stt import listen_once, is_microphone_available
from voice.emotion import detect_emotion
from utils.realtime_avatar import (
    set_idle, set_talking, set_thinking,
    get_avatar_image_path, IDLE_IMAGE, TALKING_IMAGE, AvatarState, get_state,
)

# ══════════════════════════════════════════════════════════════════════════════
# PAGE CONFIG
# ══════════════════════════════════════════════════════════════════════════════
st.set_page_config(
    page_title="AI Voice Interview",
    page_icon="🎙️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ══════════════════════════════════════════════════════════════════════════════
# CSS — Premium dark theme
# ══════════════════════════════════════════════════════════════════════════════
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

/* Global */
html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

/* Dark gradient background */
.stApp {
    background: linear-gradient(145deg, #0f0a1e 0%, #1a1040 30%, #0d1b2a 70%, #0a0f1a 100%);
}

/* Avatar container */
.avatar-container {
    text-align: center;
    padding: 20px;
    background: linear-gradient(135deg, rgba(99,102,241,0.08), rgba(139,92,246,0.08));
    border-radius: 20px;
    border: 1px solid rgba(99,102,241,0.15);
    margin-bottom: 16px;
}
.avatar-container img {
    border-radius: 50%;
    width: 180px;
    height: 180px;
    object-fit: cover;
    border: 3px solid rgba(99,102,241,0.4);
    box-shadow: 0 0 30px rgba(99,102,241,0.2);
}
.avatar-name {
    font-size: 1.3rem;
    font-weight: 700;
    color: #e2e8f0;
    margin-top: 12px;
}
.avatar-status {
    font-size: 0.85rem;
    color: #94a3b8;
    margin-top: 4px;
}
.avatar-status .dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    margin-right: 6px;
    animation: pulse 1.5s infinite;
}
.dot-speaking { background: #22c55e; }
.dot-thinking { background: #6366f1; }
.dot-idle { background: #64748b; }
.dot-listening { background: #f59e0b; }

@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
}

/* Score card */
.score-card {
    background: linear-gradient(135deg, rgba(34,197,94,0.1), rgba(99,102,241,0.1));
    border-radius: 14px;
    padding: 16px;
    border: 1px solid rgba(99,102,241,0.15);
    text-align: center;
    margin: 8px 0;
}
.score-value {
    font-size: 2.2rem;
    font-weight: 800;
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}
.score-label {
    font-size: 0.78rem;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 1px;
}

/* Emotion badge */
.emotion-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 14px;
    border-radius: 20px;
    background: rgba(99,102,241,0.1);
    border: 1px solid rgba(99,102,241,0.2);
    font-size: 0.82rem;
    color: #cbd5e1;
}

/* Progress bar */
.progress-bar-outer {
    background: rgba(255,255,255,0.06);
    border-radius: 8px;
    height: 8px;
    overflow: hidden;
    margin: 8px 0;
}
.progress-bar-inner {
    height: 100%;
    border-radius: 8px;
    transition: width 0.6s ease;
}

/* Chat styling */
.stChatMessage { border-radius: 16px !important; }

/* Mic button styling */
.mic-btn {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    width: 100%;
    padding: 14px;
    border-radius: 14px;
    font-weight: 600;
    font-size: 1rem;
    cursor: pointer;
    transition: all 0.3s ease;
}
.mic-btn-active {
    background: linear-gradient(135deg, #ef4444, #dc2626);
    color: white;
    border: none;
    box-shadow: 0 0 20px rgba(239,68,68,0.3);
}
.mic-btn-ready {
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    color: white;
    border: none;
    box-shadow: 0 0 20px rgba(99,102,241,0.3);
}

/* Header */
.interview-header {
    text-align: center;
    padding: 10px 0 20px;
}
.interview-header h1 {
    font-size: 1.8rem;
    font-weight: 800;
    background: linear-gradient(135deg, #6366f1, #a78bfa, #c084fc);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0;
}
.interview-header p {
    color: #94a3b8;
    font-size: 0.9rem;
    margin-top: 4px;
}
</style>
""", unsafe_allow_html=True)


# ══════════════════════════════════════════════════════════════════════════════
# SESSION STATE INIT
# ══════════════════════════════════════════════════════════════════════════════
def init_session():
    defaults = {
        "chat_history": [],
        "interview_state": default_state(),
        "interview_started": False,
        "is_listening": False,
        "continuous_mode": False,
        "show_evaluation": False,
        "evaluation_report": None,

        "last_emotion": {"emotion": "neutral", "emoji": "😐", "label": "Measured", "color": "#64748b"},
        "context": {
            "candidate_name": "Candidate",
            "skills": ["Python", "JavaScript", "SQL"],
            "experience": 3,
            "job_role": "Software Engineer",
            "company": "TechCorp",
            "requirements": "Python, System Design, APIs",
            "skill_gaps": [],
            "difficulty": "medium",
        },
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

init_session()


# ══════════════════════════════════════════════════════════════════════════════
# HELPER: Image to base64 for inline HTML
# ══════════════════════════════════════════════════════════════════════════════
@st.cache_data
def img_to_b64(path: str) -> str:
    try:
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except Exception:
        return ""


# ══════════════════════════════════════════════════════════════════════════════
# SIDEBAR — Config + Avatar + Scores
# ══════════════════════════════════════════════════════════════════════════════
with st.sidebar:
    # ── Avatar display ────────────────────────────────────────────────────
    avatar_img = TALKING_IMAGE if is_speaking() else IDLE_IMAGE
    b64 = img_to_b64(str(avatar_img))

    if is_speaking():
        status_html = '<span class="dot dot-speaking"></span>Speaking...'
    elif get_state() == AvatarState.THINKING:
        status_html = '<span class="dot dot-thinking"></span>Thinking...'
    elif st.session_state.get("is_listening"):
        status_html = '<span class="dot dot-listening"></span>Listening...'
    else:
        status_html = '<span class="dot dot-idle"></span>Ready'

    st.markdown(f"""
    <div class="avatar-container">
        <img src="data:image/png;base64,{b64}" alt="AI Interviewer" />
        <div class="avatar-name">Alex — AI Interviewer</div>
        <div class="avatar-status">{status_html}</div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("---")

    # ── Candidate config ──────────────────────────────────────────────────
    with st.expander("👤 Candidate Profile", expanded=not st.session_state["interview_started"]):
        ctx = st.session_state["context"]
        ctx["candidate_name"] = st.text_input("Your Name", value=ctx.get("candidate_name", ""), key="cfg_name")
        ctx["job_role"] = st.text_input("Target Role", value=ctx.get("job_role", ""), key="cfg_role")
        ctx["company"] = st.text_input("Company", value=ctx.get("company", ""), key="cfg_company")
        skills_str = st.text_area("Skills (comma-separated)", value=", ".join(ctx.get("skills", [])), key="cfg_skills", height=80)
        ctx["skills"] = [s.strip() for s in skills_str.split(",") if s.strip()]
        ctx["experience"] = st.number_input("Years of Experience", min_value=0, max_value=30, value=ctx.get("experience", 3), key="cfg_exp")
        ctx["difficulty"] = st.select_slider("Difficulty", ["easy", "medium", "hard"], value=ctx.get("difficulty", "medium"), key="cfg_diff")
        ctx["requirements"] = st.text_input("Key Requirements", value=ctx.get("requirements", ""), key="cfg_req")

    st.markdown("---")

    # ── Live Score Dashboard ──────────────────────────────────────────────
    iv = st.session_state["interview_state"]
    if iv["turn"] > 0:
        sc = iv["current_score"]
        sc_color = "#22c55e" if sc >= 7 else "#f59e0b" if sc >= 5 else "#ef4444"

        st.markdown(f"""
        <div class="score-card">
            <div class="score-value">{sc:.1f}<span style="font-size:1rem;opacity:0.6">/10</span></div>
            <div class="score-label">Live Interview Score</div>
        </div>
        """, unsafe_allow_html=True)

        # Progress bar
        st.markdown(f"""
        <div class="progress-bar-outer">
            <div class="progress-bar-inner" style="width:{min(sc*10,100):.0f}%; background:{sc_color};"></div>
        </div>
        """, unsafe_allow_html=True)

        mc1, mc2 = st.columns(2)
        mc1.metric("💪 Strong", len(iv.get("strengths", [])))
        mc2.metric("📝 Weak", len(iv.get("weaknesses", [])))
        st.metric("🎯 Questions", iv.get("questions_asked", 0))

        # Emotion
        em = st.session_state.get("last_emotion", {})
        st.markdown(f"""
        <div class="emotion-badge">
            {em.get('emoji','😐')} <span>{em.get('label','Measured')}</span>
            <span style="opacity:0.6">({em.get('polarity',0):.2f})</span>
        </div>
        """, unsafe_allow_html=True)

    # ── Controls ──────────────────────────────────────────────────────────
    st.markdown("---")
    st.session_state["continuous_mode"] = st.toggle("🔄 Continuous Listening", value=st.session_state.get("continuous_mode", False))

    if st.session_state["interview_started"]:
        if st.button("🏁 End Interview", width="stretch", type="secondary"):
            st.session_state["interview_started"] = False
            st.session_state["is_listening"] = False
            st.session_state["continuous_mode"] = False
            tts_interrupt()
            set_idle()
            
            with st.spinner("🤖 Generating detailed evaluation report..."):
                report = generate_final_evaluation(
                    st.session_state["chat_history"],
                    st.session_state["context"],
                    st.session_state["interview_state"]
                )
                st.session_state["evaluation_report"] = report
                st.session_state["show_evaluation"] = True
            st.rerun()



# ══════════════════════════════════════════════════════════════════════════════
# MAIN CONTENT
# ══════════════════════════════════════════════════════════════════════════════

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown("""
<div class="interview-header">
    <h1>🎙️ AI Voice Interview</h1>
    <p>Real-time conversational interview with AI avatar, voice, and live evaluation</p>
</div>
""", unsafe_allow_html=True)


# ── Start Interview Button ────────────────────────────────────────────────────
if not st.session_state["interview_started"]:
    if st.session_state.get("show_evaluation"):
        st.markdown("---")
        
        iv = st.session_state["interview_state"]
        sc = iv["current_score"]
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
              <div style="font-size:2.8rem; font-weight:800; color: white;">{iv.get('questions_asked', 0)}</div>
              <div style="font-size:0.85rem; color:#94a3b8;">Questions Asked</div>
            </div>
            <div style="text-align:center;">
              <div style="font-size:2.8rem; font-weight:800; color:#22c55e;">{len(iv.get('strengths', []))}</div>
              <div style="font-size:0.85rem; color:#94a3b8;">Strong Marks</div>
            </div>
            <div style="text-align:center;">
              <div style="font-size:2.8rem; font-weight:800; color:#ef4444;">{len(iv.get('weaknesses', []))}</div>
              <div style="font-size:0.85rem; color:#94a3b8;">Improvement Marks</div>
            </div>
          </div>
          <div style="margin-top:18px; font-size:1.3rem; font-weight:700; color: white !important;">Verdict: <span style="color: #a78bfa;">{verdict}</span></div>
        </div>
        """, unsafe_allow_html=True)
        
        st.markdown("### 📝 Detailed AI Evaluation Feedback")
        st.markdown(st.session_state.get("evaluation_report", "No report details generated."))
        
        st.markdown("### ✉️ Tailored Follow-up Email Draft")
        ctx = st.session_state["context"]
        st.info(f"**Subject**: Thank you for the interview - {ctx.get('candidate_name', 'Candidate')} ({ctx.get('job_role', 'Software Engineer')})\n\n"
                f"Hi {ctx.get('company', 'TechCorp')} Hiring Team,\n\n"
                f"Thank you for taking the time to speak with me today for the {ctx.get('job_role')} role. "
                f"I really enjoyed our conversation about the role's responsibilities and discussing my background in "
                f"{', '.join(ctx.get('skills', []))}.\n\n"
                f"Our discussion has furthered my excitement about joining your team. Please let me know if you need any additional information from my end.\n\n"
                f"Best regards,\n{ctx.get('candidate_name', 'Candidate')}")
        
        st.markdown("---")
        col_end1, col_end2 = st.columns(2)
        with col_end1:
            if st.button("🔄 Start New Interview", type="primary", width='stretch', key="restart_eval_btn"):
                st.session_state["show_evaluation"] = False
                st.session_state["chat_history"] = []
                st.session_state["interview_state"] = default_state()
                st.rerun()
        with col_end2:
            if st.button("❌ Close Report", type="secondary", width='stretch', key="close_eval_btn"):
                st.session_state["show_evaluation"] = False
                st.rerun()
        st.stop()

    st.markdown("---")
    c1, c2, c3 = st.columns([1, 2, 1])
    with c2:
        if st.button("🎙️ Start Interview", type="primary", width='stretch', key="start_btn"):
            st.session_state["interview_started"] = True
            st.session_state["show_evaluation"] = False
            st.session_state["evaluation_report"] = None
            st.session_state["chat_history"] = []
            st.session_state["interview_state"] = default_state()


            # Generate opening message
            set_thinking()
            ctx = st.session_state["context"]
            state = st.session_state["interview_state"]
            opening = generate_response([], ctx, "", state)
            
            if not opening:
                from app import _mock_response
                opening = _mock_response([], ctx, state)
            
            print(f"[AI Opening] {opening}")
            st.session_state["chat_history"].append({"role": "assistant", "content": opening})

            # Speak the opening (non-blocking)
            set_talking()
            speak(opening)

            time.sleep(0.2) # State commit buffer
            st.rerun()

    st.info("💡 Configure your profile in the sidebar, then click **Start Interview** to begin.")
    st.stop()


# ══════════════════════════════════════════════════════════════════════════════
# INTERVIEW IN PROGRESS
# ══════════════════════════════════════════════════════════════════════════════

# ── Display chat history ──────────────────────────────────────────────────────
for msg in st.session_state["chat_history"]:
    content = msg.get("content", "").strip()
    if not content:
        continue
    avatar = "🎙️" if msg["role"] == "assistant" else "👤"
    with st.chat_message(msg["role"], avatar=avatar):
        st.markdown(content)

# ── Microphone button ─────────────────────────────────────────────────────────
mic_col, chat_col = st.columns([1, 3])

with mic_col:
    mic_available = is_microphone_available()
    if mic_available:
        if st.button(
            "🎤 Speak" if not st.session_state.get("is_listening") else "🔴 Listening...",
            type="primary" if not st.session_state.get("is_listening") else "secondary",
            width='stretch',
            key="mic_btn",
        ):
            # Interrupt AI speech if it's talking
            if is_speaking():
                tts_interrupt()
                set_idle()

            st.session_state["is_listening"] = True
            st.rerun()
    else:
        st.warning("🎤 No mic")

# ── Process voice input (runs after rerun with is_listening=True) ─────────────
if st.session_state.get("is_listening"):
    with st.spinner("🎤 Listening... speak now"):
        user_text = listen_once(timeout=8.0, phrase_time_limit=30.0)

    st.session_state["is_listening"] = False

    if user_text:
        # Emotion detection
        st.session_state["last_emotion"] = detect_emotion(user_text)

        # Add to history
        st.session_state["chat_history"].append({"role": "user", "content": user_text})

        # Stream AI response
        with st.chat_message("user", avatar="👤"):
            st.markdown(user_text)

        with st.chat_message("assistant", avatar="🎙️"):
            set_thinking()
            ctx = st.session_state["context"]
            state = st.session_state["interview_state"]

            full_response = st.write_stream(
                generate_response_stream(
                    st.session_state["chat_history"], ctx, user_text, state,
                )
            )
            print(f"[AI Response] {full_response}")

            st.session_state["chat_history"].append({"role": "assistant", "content": full_response})

            # Speak response (non-blocking)
            set_talking()
            speak(full_response)

        st.rerun()
    else:
        st.toast("🔇 No speech detected. Try again.", icon="🎤")
        st.rerun()

# ── Text chat input (always available) ────────────────────────────────────────
user_typed = st.chat_input("Type your answer here...", key="text_input")
if user_typed:
    # Interrupt if AI is speaking
    if is_speaking():
        tts_interrupt()
        set_idle()

    # Emotion detection
    st.session_state["last_emotion"] = detect_emotion(user_typed)

    # Add to history
    st.session_state["chat_history"].append({"role": "user", "content": user_typed})

    with st.chat_message("user", avatar="👤"):
        st.markdown(user_typed)

    # Stream AI response
    with st.chat_message("assistant", avatar="🎙️"):
        set_thinking()
        ctx = st.session_state["context"]
        state = st.session_state["interview_state"]

        full_response = st.write_stream(
            generate_response_stream(
                st.session_state["chat_history"], ctx, user_typed, state,
            )
        )
        print(f"[AI Response] {full_response}")

        st.session_state["chat_history"].append({"role": "assistant", "content": full_response})

        # Speak response (non-blocking)
        set_talking()
        speak(full_response)

    set_idle()
    st.rerun()


# ── Continuous listening mode ─────────────────────────────────────────────────
if st.session_state.get("continuous_mode") and not st.session_state.get("is_listening"):
    if not is_speaking():
        # Brief pause before next listen cycle
        time.sleep(0.5)
        st.session_state["is_listening"] = True
        st.rerun()


# ── Update avatar state when TTS finishes ─────────────────────────────────────
if not is_speaking():
    set_idle()


# ── Footer ────────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown(
    "<p style='text-align:center; color:#475569; font-size:0.75rem;'>"
    "🎙️ AI Voice Interview Avatar · Powered by Google Gemini + LangChain"
    "</p>",
    unsafe_allow_html=True,
)
