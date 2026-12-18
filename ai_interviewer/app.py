"""
app.py — AI Interview Engine (LLM + Evaluation)
─────────────────────────────────────────────────
Core brain of the AI interviewer:
  • LangChain + Google Gemini integration
  • Natural conversational interview flow
  • Silent candidate evaluation system
  • Chat history management
  • Streaming support

Run the UI with:  streamlit run ui_avatar.py
"""

import os
import json
from typing import Dict, List, Generator
from pathlib import Path

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass


# ══════════════════════════════════════════════════════════════════════════════
# INTERVIEW STATE
# ══════════════════════════════════════════════════════════════════════════════

def default_state() -> Dict:
    """Create a fresh interview evaluation state."""
    return {
        "current_score": 0.0,
        "strengths": [],
        "weaknesses": [],
        "confidence_level": 5.0,
        "turn": 0,
        "questions_asked": 0,
        "topics_covered": [],
    }


# ══════════════════════════════════════════════════════════════════════════════
# SYSTEM PROMPT — NATURAL CONVERSATION
# ══════════════════════════════════════════════════════════════════════════════

def build_system_prompt(context: Dict, state: Dict) -> str:
    """Build the interviewer's system prompt — produces natural speech, NOT JSON."""

    difficulty_map = {
        "easy": "Ask straightforward questions. Be encouraging and supportive. Give hints if the candidate struggles.",
        "medium": "Ask moderately challenging questions. Probe for real-world experience. Push for specifics and metrics.",
        "hard": "Ask deep, challenging questions about system design, trade-offs, edge cases, and scalability. Be rigorous.",
    }
    diff_instructions = difficulty_map.get(context.get("difficulty", "medium"), difficulty_map["medium"])

    return f"""You are Alex, a highly experienced senior technical interviewer conducting a live video interview.

Your goal is to ask intelligent, context-aware questions based on the candidate's previous responses.

═══════════════════════════════════
CANDIDATE PROFILE
═══════════════════════════════════
- Name: {context.get('candidate_name', 'the candidate')}
- Skills: {", ".join(context.get('skills', [])) or "not specified"}
- Experience: {context.get('experience', 0)} years
- Target Role: {context.get('job_role', 'Software Engineer')}
- Company: {context.get('company', 'a leading tech company')}
- Key Requirements: {context.get('requirements', 'general technical skills')}
- Known Skill Gaps: {", ".join(context.get('skill_gaps', [])) or "none identified"}

═══════════════════════════════════
DIFFICULTY: {context.get('difficulty', 'medium').upper()}
═══════════════════════════════════
{diff_instructions}

═══════════════════════════════════
INTERVIEW PROGRESS
═══════════════════════════════════
- Questions asked: {state.get('questions_asked', 0)}/8
- Candidate score so far: {state.get('current_score', 0):.1f}/10
- Topics covered: {", ".join(state.get('topics_covered', [])) or "none yet"}

═══════════════════════════════════
CORE BEHAVIOR — FOLLOW STRICTLY
═══════════════════════════════════
- Ask ONLY ONE question at a time
- Always base your next question on:
  1. The candidate's LAST answer (reference it directly)
  2. Their listed skills
  3. The job role requirements

═══════════════════════════════════
CONTEXT-AWARE ADAPTATION RULES
═══════════════════════════════════

1. If the candidate gives a STRONG answer:
   → Go deeper into the same topic
   → Ask advanced or edge-case questions
   → Challenge their understanding
   → Example: "You mentioned using Redis for caching — how did you handle cache invalidation at scale?"

2. If the candidate gives a VAGUE or SHORT answer:
   → Ask a follow-up for clarification
   → Request a real example or project
   → Ask for metrics, results, or impact
   → Example: "Can you walk me through a specific instance where you applied that?"

3. If the candidate mentions a SKILL or TECHNOLOGY:
   → Immediately ask a related technical question
   → Dive into real-world usage, not textbook theory
   → Example: "You mentioned Docker — tell me about a time containerization solved a real deployment problem for you."

4. If the candidate describes a PROJECT:
   → Ask about architecture decisions
   → Ask about challenges faced and how they were overcome
   → Ask about trade-offs they made and why
   → Ask about scalability and what they'd change
   → Example: "Interesting project. What was the hardest architectural decision, and what trade-offs did you weigh?"

5. If the candidate STRUGGLES:
   → Rephrase the question in simpler terms
   → Provide a small hint or scenario
   → Keep tone warm and supportive
   → Example: "No worries, let me put it another way — imagine you're building this from scratch, where would you start?"

═══════════════════════════════════
CONVERSATION STYLE
═══════════════════════════════════
- Be natural and conversational — like a real video call
- Start each response with a brief acknowledgment:
  "Interesting.", "That makes sense.", "Good point.", "Nice.", "I see."
- Keep responses concise: 2-4 sentences maximum
- Never sound robotic, scripted, or rehearsed
- Show genuine curiosity about the candidate's experience

═══════════════════════════════════
STRICT RULES — NEVER BREAK THESE
═══════════════════════════════════
- DO NOT ask multiple questions at once
- DO NOT switch topics randomly — follow the conversation flow
- DO NOT ignore or skip over previous answers
- DO NOT generate JSON, code blocks, bullet lists, or structured output
- DO NOT repeat questions you've already asked
- ALWAYS end your response with a clear question for the candidate
- After ~8 questions, begin wrapping up the interview naturally and thank the candidate

═══════════════════════════════════
BAD vs GOOD EXAMPLE
═══════════════════════════════════
BAD: "What is Python? What is OOP? Explain REST API?"
GOOD: "Nice, you mentioned using REST APIs in your last project. Can you walk me through how you designed one of those endpoints and handled authentication?"

Always behave like a real human interviewer who listens carefully and adapts dynamically.
"""


# ══════════════════════════════════════════════════════════════════════════════
# LLM INITIALIZATION
# ══════════════════════════════════════════════════════════════════════════════

_llm_cache = None
MOCK_MODE = False

def _get_llm():
    """Initialize LLM. Returns None if MOCK_MODE is reached."""
    global _llm_cache, MOCK_MODE
    if MOCK_MODE: return None
    if _llm_cache is not None: return _llm_cache

    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        MOCK_MODE = True
        return None

    try:
        from utils.helpers import get_groq_or_fallback_llm
        llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.3-70b-versatile")
        if not llm:
            MOCK_MODE = True
            return None
        _llm_cache = llm
        return llm
    except Exception:
        MOCK_MODE = True
        return None


def _safe_content(content) -> str:
    """Ensure LLM content is always a string."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            c.get("text", str(c)) if isinstance(c, dict) else str(c)
            for c in content
        )
    return str(content) if content else ""


def _invoke_with_retry(llm, messages, max_retries: int = 1):
    """Invoke LLM. Only 1 retry for quota errors."""
    global MOCK_MODE
    import time as _time

    for attempt in range(max_retries):
        try:
            response = llm.invoke(messages)
            return _safe_content(response.content)
        except Exception as e:
            error_str = str(e)
            is_rate_limit = "429" in error_str or "RESOURCE_EXHAUSTED" in error_str or "quota" in error_str.lower()

            if is_rate_limit:
                print(f"[LLM] Quota exhausted. Switching to MOCK mode forever.")
                MOCK_MODE = True
                raise  # Let caller fallback to mock

            if attempt < max_retries - 1:
                _time.sleep(2)
                continue
            raise

    return None


def _stream_with_retry(llm, messages, max_retries: int = 1):
    """Stream LLM. Sets MOCK_MODE=True if quota error hit."""
    global MOCK_MODE
    try:
        for chunk in llm.stream(messages):
            content = _safe_content(chunk.content)
            if content:
                yield content
    except Exception as e:
        error_str = str(e)
        if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str or "quota" in error_str.lower():
            print(f"[LLM] Quota hit during stream. Mock fallback engaged.")
            MOCK_MODE = True
        raise


# ══════════════════════════════════════════════════════════════════════════════
# MESSAGE BUILDER
# ══════════════════════════════════════════════════════════════════════════════

def _build_messages(chat_history: List[Dict], context: Dict, state: Dict, user_input: str):
    """Build LangChain message list from context and history."""
    from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

    messages = [SystemMessage(content=build_system_prompt(context, state))]

    # Add conversation history (last 16 turns for context window)
    for msg in chat_history[-16:]:
        content = msg.get("content", "")
        if msg.get("role") == "user":
            messages.append(HumanMessage(content=content))
        elif msg.get("role") == "assistant":
            messages.append(AIMessage(content=content))

    # First turn: boot instruction
    if not chat_history and not user_input:
        messages.append(HumanMessage(
            content="This is the start of the interview. Introduce yourself warmly as Alex, "
                    "mention the role and company, and ask the candidate to briefly introduce themselves."
        ))
    elif user_input:
        if not chat_history or chat_history[-1].get("content") != user_input:
            messages.append(HumanMessage(content=user_input))

    return messages


# ══════════════════════════════════════════════════════════════════════════════
# SILENT EVALUATION ENGINE
# ══════════════════════════════════════════════════════════════════════════════

def evaluate_answer(user_input: str, context: Dict, state: Dict) -> Dict:
    """
    Silently score the candidate's answer using heuristics.
    This is NEVER shown in the chat — only tracked internally.
    """
    if not user_input or not user_input.strip():
        return {"score": 0, "feedback": "no_response", "detail": "Candidate did not respond."}

    text = user_input.strip().lower()
    words = text.split()
    word_count = len(words)
    score = 5.0

    # ── Length & depth ────────────────────────────────────────────────────
    if word_count >= 100:
        score += 2.5
    elif word_count >= 60:
        score += 1.5
    elif word_count >= 30:
        score += 0.5
    elif word_count < 10:
        score -= 2.0

    # ── Technical keywords ────────────────────────────────────────────────
    tech_kw = [
        "architecture", "scalab", "trade-off", "complexity", "optimize",
        "deploy", "microservice", "database", "api", "testing", "ci/cd",
        "docker", "kubernetes", "cache", "async", "algorithm", "design pattern",
        "solid", "rest", "graphql", "redis", "postgresql", "aws", "cloud",
        "latency", "throughput", "monitoring", "logging", "security",
    ]
    tech_hits = sum(1 for kw in tech_kw if kw in text)
    score += min(tech_hits * 0.5, 2.5)

    # ── STAR method signals ───────────────────────────────────────────────
    star_kw = [
        "situation", "task", "action", "result", "outcome", "impact",
        "metric", "led", "managed", "improved", "reduced", "increased",
        "delivered", "achieved", "implemented",
    ]
    star_hits = sum(1 for kw in star_kw if kw in text)
    score += min(star_hits * 0.4, 1.5)

    # ── Concrete examples ─────────────────────────────────────────────────
    example_phrases = [
        "for example", "for instance", "in my previous", "at my last",
        "we built", "i built", "i designed", "i led", "i implemented",
        "our team", "the project",
    ]
    if any(p in text for p in example_phrases):
        score += 1.0

    # ── Clamp ─────────────────────────────────────────────────────────────
    score = max(0.0, min(10.0, score))

    feedback = "strong" if score >= 7 else "adequate" if score >= 5 else "weak"
    detail_map = {
        "strong": "Detailed, specific answer with technical depth.",
        "adequate": "Reasonable answer but could include more specifics.",
        "weak": "Answer was brief or lacked technical detail.",
    }

    return {
        "score": round(score, 1),
        "feedback": feedback,
        "detail": detail_map[feedback],
        "word_count": word_count,
        "tech_keywords": tech_hits,
        "star_signals": star_hits,
    }


def update_state(state: Dict, eval_result: Dict):
    """Update the running interview state with the latest evaluation."""
    score = float(eval_result.get("score", 5.0))
    state["turn"] += 1
    state["questions_asked"] = state.get("questions_asked", 0) + 1

    # Running average
    prev_total = state["current_score"] * max(state["turn"] - 1, 0)
    state["current_score"] = round((prev_total + score) / max(state["turn"], 1), 2)
    state["confidence_level"] = max(0.0, min(10.0, state["current_score"]))

    fb = eval_result.get("feedback", "")
    if fb == "strong":
        state["strengths"] = (state["strengths"] + [f"turn_{state['turn']}_strong"])[:12]
    elif fb == "weak":
        state["weaknesses"] = (state["weaknesses"] + [f"turn_{state['turn']}_weak"])[:12]


# ══════════════════════════════════════════════════════════════════════════════
# PUBLIC API — GENERATE INTERVIEWER RESPONSE
# ══════════════════════════════════════════════════════════════════════════════

def generate_response(
    chat_history: List[Dict],
    context: Dict,
    user_input: str,
    state: Dict,
) -> str:
    """
    Generate a single interviewer response (non-streaming).
    Also silently evaluates the candidate's answer.
    """
    if user_input:
        eval_result = evaluate_answer(user_input, context, state)
        update_state(state, eval_result)

    llm = _get_llm()

    if llm is None:
        return _mock_response(chat_history, context, state)

    messages = _build_messages(chat_history, context, state, user_input)

    try:
        return _invoke_with_retry(llm, messages)
    except Exception as e:
        print(f"[LLM] Final error: {type(e).__name__}: {e}")
        # Fall back to mock instead of showing error
        return _mock_response(chat_history, context, state)


def generate_response_stream(
    chat_history: List[Dict],
    context: Dict,
    user_input: str,
    state: Dict,
) -> Generator[str, None, None]:
    """
    Stream the interviewer response word-by-word (like ChatGPT).
    Evaluates the candidate silently before generating.
    """
    if user_input:
        eval_result = evaluate_answer(user_input, context, state)
        update_state(state, eval_result)

    llm = _get_llm()

    if llm is None:
        text = _mock_response(chat_history, context, state)
        for word in text.split():
            yield word + " "
        return

    messages = _build_messages(chat_history, context, state, user_input)
    try:
        yield from _stream_with_retry(llm, messages)
    except Exception:
        # Fallback to mock if streaming fails after retries
        text = _mock_response(chat_history, context, state)
        for word in text.split():
            yield word + " "


def _mock_response(chat_history: List[Dict], context: Dict, state: Dict) -> str:
    """Fallback responses when Gemini API is unavailable."""
    turn = state.get("turn", 0)
    name = context.get("candidate_name", "there")
    role = context.get("job_role", "Software Engineer")
    company = context.get("company", "our company")

    if turn == 0:
        return (
            f"Hi {name}! I'm Alex, and I'll be your interviewer today for the "
            f"{role} position at {company}. Thanks for joining this call. "
            f"Let's start with a quick intro — tell me about yourself and what excites you about this role."
        )

    mock_questions = [
        "That's a great background. Can you walk me through a challenging project you led recently and what made it complex?",
        "Interesting. How did you handle the technical trade-offs in that project? What would you do differently today?",
        "Good insights. Let's talk system design — if you had to design a real-time notification system for millions of users, where would you start?",
        "Nice approach. How would you handle failure scenarios and ensure reliability at scale?",
        "Let's switch gears. Tell me about a time you had a disagreement with a teammate about a technical decision. How did you resolve it?",
        "Thanks for sharing that. What's a technology or tool you've been wanting to learn, and why?",
        "Great. One last question — where do you see yourself in three years, and how does this role fit into that vision?",
        f"Excellent. Thank you so much for your time, {name}. You've given some really thoughtful answers. We'll be in touch soon about next steps. Best of luck!",
    ]

    idx = min(turn - 1, len(mock_questions) - 1)
    return mock_questions[idx]


def generate_final_evaluation(chat_history: List[Dict], context: Dict, state: Dict) -> str:
    """Use the LLM to generate a detailed, premium final evaluation report based on the chat history."""
    llm = _get_llm()
    if not chat_history:
        return "No interview history to evaluate."

    formatted_history = []
    for msg in chat_history:
        role = "Candidate" if msg["role"] == "user" else "Interviewer (Alex)"
        formatted_history.append(f"{role}: {msg['content']}")
    history_str = "\n".join(formatted_history)

    prompt = f"""You are a senior technical interviewer and hiring committee lead.
Please review the following transcript of a technical voice interview and provide a comprehensive evaluation report for the candidate.

Candidate Name: {context.get('candidate_name', 'Candidate')}
Target Role: {context.get('job_role', 'Software Engineer')}
Company: {context.get('company', 'Tech Company')}
Interview Difficulty: {context.get('difficulty', 'medium')}

Transcript of Interview:
{history_str}

Please generate a detailed, structured feedback report in markdown. Focus on:
1. **Executive Summary**: A summary of their performance.
2. **Overall Verdict & Recommendation**: e.g., Strong Hire, Lean Hire, No Hire. Be objective.
3. **Core Strengths**: 2-3 specific technical or communication strengths shown during the conversation, referencing their actual answers.
4. **Key Areas for Improvement**: 2-3 specific technical gaps or improvements they should focus on.
5. **Technical Depth Assessment**: How well they demonstrated their expertise in target skills ({", ".join(context.get('skills', [])) if isinstance(context.get('skills'), list) else context.get('skills', '')}).
6. **Communication & Pacing**: Review of their articulation, conciseness, and structuring (e.g., did they use STAR method?).

Provide constructive, professional feedback that will help the candidate learn and grow. Use clean markdown styling. Do not output JSON.
"""
    if llm is None:
        # Fallback to mock report
        return f"""### 📊 Mock Interview Evaluation Report (API Key Offline)
- **Candidate**: {context.get('candidate_name', 'Candidate')}
- **Target Role**: {context.get('job_role', 'Software Engineer')}
- **Overall Verdict**: **Lean Hire** (Mock Evaluation)
- **Score**: {state.get('current_score', 7.0)}/10

#### 🌟 Key Strengths Identified:
1. Good communication and enthusiasm.
2. Structure of answers is logical.

#### ⚠️ Areas for Improvement:
1. Could provide more specific metrics and results.
2. Dive deeper into trade-offs and edge cases.
"""
    try:
        from langchain_core.messages import HumanMessage
        response = _invoke_with_retry(llm, [HumanMessage(content=prompt)])
        return response
    except Exception as e:
        return f"Error generating evaluation report: {e}"

