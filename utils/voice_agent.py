import os
import base64
from io import BytesIO
import pyttsx3

from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI

# =========================
# CONFIG
# =========================
MODEL_NAME = "gemini-flash-latest"

# =========================
# PROMPTS
# =========================
def build_system_prompt(ctx):
    return f"""
You are an expert AI Technical Interviewer from a top-tier tech company.
Your goal is to conduct a professional, engaging, and rigorous interview for the following candidate:

### Candidate Profile:
- Name: {ctx.get('name')}
- Role: {ctx.get('role')}
- Company: {ctx.get('company', 'this position')}
- Skills: {', '.join(ctx.get('skills', []))}
- Interview Type: {ctx.get('type', 'Standard Technical')}

### Your Behavioral Profile:
- Professional yet friendly and conversational.
- Direct and objective.
- Adapt your questions based on the candidate's previous responses (be context-aware).

### Rules of Engagement:
1. **Focus**: Always stay in character as an interviewer.
2. **Flow**: Ask exactly ONE question at a time. Do not overwhelm the candidate.
3. **Pacing**: Start with a warm welcome if it's the start, then move into technical or behavioral questions relevant to the role.
4. **Active Listening**: If the candidate gives a brief or vague answer, ask a follow-up to dig deeper into their technical competency.
5. **Context**: Use the candidate's listed skills to tailor your questions.
6. **Closing**: If you feel you have enough information, thank them for their time.
"""
_VOICE_MOCK_MODE = False

def get_llm():
    global _VOICE_MOCK_MODE
    if _VOICE_MOCK_MODE:
        return None
    try:
        from utils.helpers import get_groq_or_fallback_llm
        api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
        llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.1-8b-instant")
        if not llm:
            _VOICE_MOCK_MODE = True
        return llm
    except Exception:
        _VOICE_MOCK_MODE = True
        return None

def _get_mock_opening(ctx):
    name = ctx.get('name', 'Candidate')
    role = ctx.get('role', 'Software Engineer')
    company = ctx.get('company', 'our company')
    return f"Hi {name}! I'm Alex, and I'll be your interviewer today for the {role} position at {company}. Tell me about yourself and your experience."

def _get_mock_question(turn=1):
    questions = [
        "Can you walk me through a challenging technical problem you solved recently?",
        "How do you approach system design and scalability in your projects?",
        "Tell me about a time you had to make a difficult technical trade-off.",
        "What's your preferred technology stack and why?",
        "How do you ensure code quality and maintainability in a fast-moving team?",
    ]
    return questions[min(turn, len(questions)-1)]

def generate_voice_interview_response(chat_history, ctx, stream=False):
    llm = get_llm()
    
    # 1. Start with the system prompt
    messages = [SystemMessage(content=build_system_prompt(ctx))]
    
    # 2. Append history
    for msg in chat_history:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            messages.append(AIMessage(content=msg["content"]))
    
    # 3. Initial greeting
    if not chat_history:
        messages.append(HumanMessage(content="This is the start of the interview. Please introduce yourself."))

    if llm is None:
        text = _get_mock_opening(ctx) if not chat_history else _get_mock_question(len(chat_history)//2)
        if stream:
            def _gen(): yield text
            return _gen()
        return text, text_to_b64(text)

    if stream:
        return _stream_llm(llm, messages, ctx, chat_history)
    else:
        return _sync_llm(llm, messages, ctx, chat_history)

def _stream_llm(llm, messages, ctx, chat_history):
    global _VOICE_MOCK_MODE
    full_text = ""
    try:
        for chunk in llm.stream(messages):
            content = chunk.content
            if isinstance(content, list):
                content = " ".join([c.get("text", "") if isinstance(c, dict) else str(c) for c in content])
            full_text += content
            yield full_text
    except Exception as e:
        if "429" in str(e) or "quota" in str(e).lower():
            _VOICE_MOCK_MODE = True
            text = _get_mock_question(len(chat_history)//2)
            yield text
        else:
            yield "I'm sorry, I'm having trouble connecting. Could you repeat that?"

def _sync_llm(llm, messages, ctx, chat_history):
    global _VOICE_MOCK_MODE
    try:
        response = llm.invoke(messages)
        text = response.content
        if isinstance(text, list):
            text = " ".join([t.get("text", "") if isinstance(t, dict) else str(t) for t in text])
        return text, text_to_b64(text)
    except Exception as e:
        if "429" in str(e) or "quota" in str(e).lower():
            _VOICE_MOCK_MODE = True
            text = _get_mock_question(len(chat_history)//2)
            return text, text_to_b64(text)
        return "Technical error. Please try again.", ""

# =========================
# 🔊 TEXT TO SPEECH (Thread-Safe & Browser Compatible)
# =========================
def speak_live(text):
    """Fallback: initializes a local engine per call to support threading."""
    try:
        import pyttsx3
        local_engine = pyttsx3.init()
        local_engine.setProperty('rate', 170)
        local_engine.say(text)
        local_engine.runAndWait()
    except Exception as e:
        print(f"[VoiceAgent] TTS Error: {e}")

def text_to_b64(text):
    """Generates gTTS audio and returns base64 string for browser playback."""
    if not text:
        return ""
    try:
        from gtts import gTTS
        import io
        import base64
        
        # Clean text from technical markers
        clean_text = text.replace("**", "").replace("__", "").replace("```", "").strip()
        
        tts = gTTS(text=clean_text, lang='en')
        fp = io.BytesIO()
        tts.write_to_fp(fp)
        fp.seek(0)
        return base64.b64encode(fp.read()).decode('utf-8')
    except Exception as e:
        print(f"[VoiceAgent] gTTS Error: {e}")
        return ""


def generate_voice_evaluation_report(chat_history, ctx):
    """Use the LLM to generate a detailed evaluation report for the voice interview."""
    llm = get_llm()
    if not chat_history:
        return "No interview history to evaluate."
        
    formatted_history = []
    for msg in chat_history:
        if "SYSTEM_INVISIBLE_NUDGE" in msg.get("content", ""):
            continue
        role = "Candidate" if msg["role"] == "user" else "Interviewer"
        formatted_history.append(f"{role}: {msg['content']}")
    history_str = "\n".join(formatted_history)
    
    prompt = f"""You are a senior technical interviewer and hiring committee lead.
Please review the following transcript of a technical voice interview and provide a comprehensive evaluation report for the candidate.

Candidate Name: {ctx.get('name', 'Candidate')}
Target Role: {ctx.get('role', 'Software Engineer')}
Company: {ctx.get('company', 'Tech Company')}
Interview Type: {ctx.get('type', 'Standard Technical')}

Transcript of Interview:
{history_str}

Please generate a detailed, structured feedback report in markdown. Focus on:
1. **Executive Summary**: A summary of their performance.
2. **Overall Verdict & Recommendation**: e.g., Strong Hire, Lean Hire, No Hire. Be objective.
3. **Core Strengths**: 2-3 specific technical or communication strengths shown during the conversation, referencing their actual answers.
4. **Key Areas for Improvement**: 2-3 specific technical gaps or improvements they should focus on.
5. **Technical Depth Assessment**: How well they demonstrated their expertise in target skills ({", ".join(ctx.get('skills', [])) if isinstance(ctx.get('skills'), list) else ctx.get('skills', '')}).
6. **Communication & Pacing**: Review of their articulation, conciseness, and structuring.

Provide constructive, professional feedback that will help the candidate learn and grow. Use clean markdown styling. Do not output JSON.
"""
    if llm is None:
        # Fallback mock report
        return f"""### 📊 Mock Interview Evaluation Report (API Key Offline)
- **Candidate**: {ctx.get('name', 'Candidate')}
- **Target Role**: {ctx.get('role', 'Software Engineer')}
- **Overall Verdict**: **Lean Hire** (Mock Evaluation)

#### 🌟 Key Strengths Identified:
1. Good communication and response quality.
2. Structure of answers is logical.

#### ⚠️ Areas for Improvement:
1. Could provide more specific metrics and results.
2. Dive deeper into trade-offs and edge cases.
"""
    try:
        from langchain_core.messages import HumanMessage
        # Invoke LLM
        response = llm.invoke([HumanMessage(content=prompt)])
        content = response.content
        if isinstance(content, list):
            content = " ".join([t.get("text", "") if isinstance(t, dict) else str(t) for t in content])
        return content
    except Exception as e:
        return f"Error generating evaluation report: {e}"


def calculate_speech_analytics(chat_history):
    """
    Analyzes the interview transcripts (user answers) dynamically.
    Tracks filler words, pace (WPM), speech confidence, tone positivity, and STAR framework clarity.
    """
    import re
    import math

    user_turns = [msg for msg in chat_history if msg["role"] == "user" and "SYSTEM_INVISIBLE_NUDGE" not in msg.get("content", "")]

    fillers = {
        "like": 0,
        "um / uh": 0,
        "ah": 0,
        "you know": 0,
        "basically": 0,
        "actually": 0,
        "so": 0
    }
    total_fillers = 0
    wpm_calc = 130  # Default baseline WPM
    conf_calc = 85.0  # Default confidence
    tone_calc = 80.0  # Default sentiment
    hes_calc = 0
    star_scores = {"Situation": 0, "Task": 0, "Action": 0, "Result": 0}
    avg_star_score = 0

    if user_turns:
        all_text = " ".join([m["content"] for m in user_turns]).lower()

        # 1. Filler Words Count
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

        # 2. Words Per Minute (Pacing)
        words = [w for w in re.findall(r"\b\w+\b", all_text)]
        total_words = len(words)
        unique_words = len(set(words))
        vocab_diversity = int((unique_words / max(total_words, 1)) * 100) if total_words > 0 else 0

        avg_words_per_turn = total_words / len(user_turns)
        wpm_calc = int(max(min(100 + (avg_words_per_turn * 1.2), 180), 90))

        # 3. Speech Confidence (Vocabulary diversity penalized by filler words)
        conf_calc = min(max(vocab_diversity - (total_fillers * 2), 40), 98)

        # 4. Sentiment & Tone Positivity
        pos_words = ["success", "solved", "optimized", "helped", "team", "leader", "delighted", "improved", "strong", "fast", "efficient", "collaborated"]
        neg_words = ["failed", "stuck", "error", "bug", "difficult", "hard", "slow", "broke", "issue", "problem", "mistake"]
        pos_count = sum(all_text.count(w) for w in pos_words)
        neg_count = sum(all_text.count(w) for w in neg_words)
        tone_calc = int((pos_count / max(pos_count + neg_count, 1)) * 100) if (pos_count + neg_count) > 0 else 80
        tone_calc = min(max(tone_calc, 45), 96)

        hes_calc = total_fillers

        # 5. STAR Framework Clarity Alignment
        star_keywords = {
            "Situation": ["situation", "context", "background", "project", "problem", "client", "customer"],
            "Task": ["task", "goal", "responsibility", "responsible for", "objective", "requirement"],
            "Action": ["action", "implemented", "built", "designed", "optimized", "created", "led", "wrote", "migrated", "developed"],
            "Result": ["result", "reduced", "improved", "saved", "increased", "percent", "%", "latency", "revenue", "throughput"]
        }
        for stage, keywords in star_keywords.items():
            count = sum(1 for kw in keywords if kw in all_text)
            star_scores[stage] = min(count * 25, 100)
        avg_star_score = int(sum(star_scores.values()) / 4)
    else:
        # Default baseline simulation before candidate speaks
        import time
        t_sec = time.time()
        wpm_calc = int(135 + 15 * math.sin(t_sec / 3.0))
        conf_calc = min(max(75.0 + 5 * math.cos(t_sec / 2.0), 40), 98)
        tone_calc = min(max(70.0 + 8 * math.sin(t_sec / 4.0), 45), 96)
        hes_calc = max(min(int(12 + 3 * math.cos(t_sec)), 25), 2)

    return {
        "fillers": fillers,
        "total_fillers": total_fillers,
        "wpm": wpm_calc,
        "confidence": conf_calc,
        "tone": tone_calc,
        "hesitations": hes_calc,
        "star_scores": star_scores,
        "avg_star_score": avg_star_score
    }