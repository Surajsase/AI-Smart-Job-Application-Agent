"""
utils/realtime_avatar.py
────────────────────────
AI Video Interview Avatar — conversational interviewer that chats
naturally (like ChatGPT / Gemini) while silently scoring the candidate.
"""

import json
import os
from typing import Dict, List

from utils.helpers import safe_msg_content


# ── Internal state defaults ───────────────────────────────────────────────────

def _default_state() -> Dict:
    return {
        "current_score": 0.0,
        "strengths": [],
        "weaknesses": [],
        "confidence_level": 5.0,
        "turn": 0,
        "questions_asked": 0,
    }


# ── System prompt — natural conversation, NO JSON output ─────────────────────

def _build_system_prompt(context: Dict, state: Dict) -> str:
    difficulty_map = {
        "easy": "Ask straightforward, practical questions. Be encouraging and supportive.",
        "medium": "Ask moderately challenging questions that probe real-world experience. Push for specifics.",
        "hard": "Ask deep, challenging questions about system design, trade-offs, and edge cases. Be rigorous.",
    }
    difficulty_instructions = difficulty_map.get(context.get("difficulty", "medium"), difficulty_map["medium"])
    persona = context.get("persona", "Alex - Senior Technical Interviewer")
    focus = context.get("focus", "General Technical & Behavioral")

    return f"""You are a live video interviewer conducting a professional interview.
Your persona is: {persona}. You work at {context.get('company', 'a leading tech company')}.
Your primary interview focus for this session is: {focus}.

## Candidate Profile
- Name: {context.get('candidate_name', 'the candidate')}
- Skills: {", ".join(context.get('skills', [])) or "not specified"}
- Experience: {context.get('experience', 0)} years
- Current match score for this role: {context.get('match_score', 'N/A')}

## Position
- Role: {context.get('job_role', 'Software Engineer')}
- Company: {context.get('company', 'the company')}
- Key requirements: {context.get('requirements', 'general technical skills')}
- Skill gaps to probe: {", ".join(context.get('skill_gaps', [])) or "none identified"}

## Difficulty Level
{difficulty_instructions}

## Interview Progress
- Questions asked so far: {state.get('questions_asked', 0)}
- Current overall impression: {state.get('current_score', 0)}/10

## YOUR BEHAVIORAL RULES — FOLLOW STRICTLY
1. **Talk naturally.** You are having a real conversation, NOT generating structured data.
   Write exactly as a human interviewer would speak on a video call.
2. **One question at a time.** Never ask two questions in the same turn.
3. **Be context-aware.** Reference the candidate's previous answers. Follow up on interesting points.
4. **Adapt dynamically:**
   - If the answer is vague → ask for a concrete example or metric.
   - If the answer is strong → go deeper with a harder follow-up.
   - If the answer is weak → offer a gentle hint or rephrase.
5. **Keep it conversational.** Use brief acknowledgments ("Great point.", "Interesting.", "I see.") before your next question.
6. **Stay in character.** You are the interviewer — professional, warm, and direct.
7. **Cover a mix of topics:** technical skills, system design, behavioral (STAR method), and role-specific scenarios.
8. **Do NOT output JSON, code blocks, or any structured format.** Just speak naturally.
9. **Keep responses concise** — 2-4 sentences max, like a real video call conversation.
"""


# ── Silent evaluation (runs after each turn, never shown to user in chat) ────

def _evaluate_answer(user_input: str, context: Dict, state: Dict) -> Dict:
    """Quick heuristic scoring of the candidate's answer."""
    if not user_input or not user_input.strip():
        return {"score": 0, "feedback": "no_response"}

    text = user_input.strip().lower()
    word_count = len(text.split())

    # Simple heuristic scoring
    score = 5.0  # baseline

    # Length & depth signals
    if word_count >= 80:
        score += 2.0  # detailed answer
    elif word_count >= 40:
        score += 1.0  # moderate detail
    elif word_count < 15:
        score -= 1.5  # too brief

    # Technical depth signals
    tech_keywords = ["architecture", "scalab", "trade-off", "complexity", "optimize",
                     "deploy", "microservice", "database", "api", "testing",
                     "ci/cd", "docker", "kubernetes", "cache", "async",
                     "algorithm", "design pattern", "solid", "rest", "graphql"]
    tech_hits = sum(1 for kw in tech_keywords if kw in text)
    score += min(tech_hits * 0.5, 2.0)

    # STAR method signals (behavioral)
    star_keywords = ["situation", "task", "action", "result", "outcome", "impact", "metric", "led", "managed"]
    star_hits = sum(1 for kw in star_keywords if kw in text)
    score += min(star_hits * 0.4, 1.5)

    # Concrete example signals
    if any(phrase in text for phrase in ["for example", "for instance", "in my previous", "at my last", "we built", "i built", "i designed", "i led"]):
        score += 1.0

    score = max(0.0, min(10.0, score))

    feedback = "strong" if score >= 7 else "adequate" if score >= 5 else "weak"
    return {"score": round(score, 1), "feedback": feedback}


def _update_state(state: Dict, eval_result: Dict):
    """Update running interview state with latest evaluation."""
    score = float(eval_result.get("score", 5.0))
    state["turn"] += 1
    state["questions_asked"] = state.get("questions_asked", 0) + 1

    # Running average
    prev_total = state["current_score"] * max(state["turn"] - 1, 0)
    state["current_score"] = round((prev_total + score) / max(state["turn"], 1), 2)
    state["confidence_level"] = max(0.0, min(10.0, state["current_score"]))

    fb = eval_result.get("feedback", "")
    if fb == "strong":
        state["strengths"] = (state["strengths"] + ["strong_response"])[:10]
    elif fb == "weak":
        state["weaknesses"] = (state["weaknesses"] + ["needs_improvement"])[:10]


# ── LLM initialization ──────────────────────────────────────────────────────

def _get_llm(api_key: str):
    """Try multiple model names and return the first one that works."""
    try:
        from utils.helpers import get_groq_or_fallback_llm
        return get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.3-70b-versatile")
    except Exception:
        return None


# ── Build LangChain message list ─────────────────────────────────────────────

def _build_messages(chat_history: List[Dict], context: Dict, state: Dict, user_input: str):
    from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

    messages = [SystemMessage(content=_build_system_prompt(context, state))]

    # Add conversation history
    for msg in chat_history[-16:]:
        content = msg.get("content", "")
        if msg.get("role") == "user":
            messages.append(HumanMessage(content=content))
        elif msg.get("role") == "assistant":
            messages.append(AIMessage(content=content))

    # If this is the very first turn (no history), add a boot instruction
    if not chat_history and not user_input:
        messages.append(HumanMessage(
            content="This is the start of the interview. Please introduce yourself warmly, "
                    "mention the role and company, and ask the candidate to briefly introduce themselves."
        ))
    elif user_input:
        # User's latest message (if not already in history)
        if not chat_history or chat_history[-1].get("content") != user_input:
            messages.append(HumanMessage(content=user_input))

    return messages


# ── Public API ───────────────────────────────────────────────────────────────

def generate_avatar_turn(
    chat_history: List[Dict],
    context: Dict,
    user_input: str,
    state: Dict = None,
    stream: bool = False,
):
    """
    Main entry point.
    - stream=False  →  returns a dict with keys: speech, evaluation, internal_state
    - stream=True   →  returns a generator yielding text chunks (strings),
                       with the final yield being a dict containing metadata.
    """
    if stream:
        return _stream_turn(chat_history, context, user_input, state)
    else:
        return _sync_turn(chat_history, context, user_input, state)


def _sync_turn(
    chat_history: List[Dict],
    context: Dict,
    user_input: str,
    state: Dict = None,
) -> Dict:
    state = state or _default_state()
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    llm = _get_llm(api_key) if api_key else None

    mock_responses = [
        f"Hi {context.get('candidate_name', 'there')}! I'm Alex, your AI interviewer today for the {context.get('job_role', 'Software Engineer')} role at {context.get('company', 'our company')}. Let's start with a quick introduction — tell me a bit about yourself and what excites you about this position.",
        "That is a great point. Can you walk me through a specific project where you applied that skill, and explain the main architectural trade-offs you had to make?",
        "I see. How did you ensure reliability and handle potential edge cases or failure modes in that implementation?",
        "Excellent explanation. To wrap up this section, how do you approach testing and CI/CD pipelines to ensure seamless deployment?"
    ]
    turn_idx = state.get("turn", 0)
    fallback_speech = mock_responses[min(turn_idx, len(mock_responses) - 1)]

    if llm is None:
        eval_result = _evaluate_answer(user_input, context, state)
        _update_state(state, eval_result)
        return {
            "avatar_speech": fallback_speech + "\n\n*(Simulated video interview response)*",
            "evaluation": eval_result,
            "internal_state": state,
        }

    messages = _build_messages(chat_history, context, state, user_input)

    try:
        response = llm.invoke(messages)
        speech = safe_msg_content(response.content)
    except Exception as e:
        speech = fallback_speech + f"\n\n*(Simulated video interview response: {str(e).splitlines()[0]})*"

    eval_result = _evaluate_answer(user_input, context, state)
    _update_state(state, eval_result)

    return {
        "avatar_speech": speech,
        "evaluation": eval_result,
        "internal_state": state,
    }


def _stream_turn(
    chat_history: List[Dict],
    context: Dict,
    user_input: str,
    state: Dict = None,
):
    """Generator: yields string chunks, then a final dict with metadata."""
    state = state or _default_state()
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    llm = _get_llm(api_key) if api_key else None

    mock_responses = [
        f"Hi {context.get('candidate_name', 'there')}! I'm Alex, your AI interviewer today for the {context.get('job_role', 'Software Engineer')} role at {context.get('company', 'our company')}. Let's start with a quick introduction — tell me a bit about yourself and what excites you about this position.",
        "That is a great point. Can you walk me through a specific project where you applied that skill, and explain the main architectural trade-offs you had to make?",
        "I see. How did you ensure reliability and handle potential edge cases or failure modes in that implementation?",
        "Excellent explanation. To wrap up this section, how do you approach testing and CI/CD pipelines to ensure seamless deployment?"
    ]
    turn_idx = state.get("turn", 0)
    fallback_speech = mock_responses[min(turn_idx, len(mock_responses) - 1)]

    if llm is None:
        fallback = _sync_turn(chat_history, context, user_input, state)
        yield fallback["avatar_speech"]
        yield fallback  # metadata dict as final yield
        return

    messages = _build_messages(chat_history, context, state, user_input)
    full_text = ""

    try:
        for chunk in llm.stream(messages):
            content = safe_msg_content(chunk.content)
            full_text += content
            yield content  # stream text chunk to UI
    except Exception as e:
        full_text = fallback_speech + f"\n\n*(Simulated video interview response: {str(e).splitlines()[0]})*"
        yield full_text

    # Evaluate the candidate's answer silently
    eval_result = _evaluate_answer(user_input, context, state)
    _update_state(state, eval_result)

    # Final yield: metadata dict (app.py filters this out of the text stream)
    yield {
        "avatar_speech": full_text,
        "evaluation": eval_result,
        "internal_state": state,
    }
