"""
nlp/interview_prep.py

Generates interview preparation notes and questions using LLM API.
"""
import os
import signal
from contextlib import contextmanager
from utils.helpers import get_groq_or_fallback_llm, safe_msg_content


class TimeoutException(Exception):
    """Custom exception for timeout handling."""
    pass


@contextmanager
def timeout_handler(seconds=8):
    """Context manager for timeout handling."""
    def signal_handler(signum, frame):
        raise TimeoutException(f"LLM call timed out after {seconds} seconds")
    
    # Note: signal-based timeouts only work on Unix; on Windows we'll catch real exceptions
    try:
        old_handler = signal.signal(signal.SIGALRM, signal_handler)
        signal.alarm(seconds)
    except (ValueError, AttributeError):
        # Windows doesn't support signal.SIGALRM
        old_handler = None
    
    try:
        yield
    finally:
        if old_handler is not None:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)


def generate_prep_questions_fast_fallback(user_data: dict, job_data: dict) -> str:
    """Quick fallback response when LLM is unavailable or times out."""
    job_title = job_data.get("title", "the role")
    job_co = job_data.get("company", "the company")
    skills = user_data.get("skills", [])
    missing_skills = job_data.get("missing_skills", [])[:2]
    
    questions = [
        f"1. **Can you explain your experience with {skills[0] if skills else 'your key technologies'}?**\n   → Focus on: Real projects, impact, lessons learned. Use STAR format (Situation-Task-Action-Result).",
    ]
    
    if len(skills) > 1:
        questions.append(f"2. **How would you approach learning {missing_skills[0] if missing_skills else 'new technologies'} quickly if you join our team?**\n   → Show: Self-learning mindset, resourcefulness, collaboration with teammates.")
    
    if len(skills) > 2:
        questions.append(f"3. **Describe a challenging problem you solved using {skills[-1]}. What was your approach and the outcome?**\n   → Details: Trade-offs considered, scalability, optimization, team coordination.")
    
    return (
        f"**Interview Prep for {job_title} at {job_co}**\n\n"
        f"*Generated from template (LLM busy - using cached strategy)*\n\n"
        + "\n\n".join(questions)
        + f"\n\n**💡 Pro Tips:**\n"
        f"- Research {job_co}: Recent news, products, culture\n"
        f"- Prepare 3-4 STAR stories showcasing {', '.join(skills[:2])}\n"
        f"- Ask thoughtful questions about team, tech stack, growth\n"
        f"- Mention how you'll bridge gap in: {', '.join(missing_skills[:2]) if missing_skills else 'emerging skills'}"
    )


def generate_prep_questions(user_data: dict, job_data: dict) -> str:
    """
    Generates tailored mock interview questions by cross-referencing
    the user's skills against the job requirements.
    
    Includes timeout handling and automatic fallback to template-based response.
    """
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY", "")
    
    job_title = job_data.get("title", "the role")
    job_co = job_data.get("company", "the company")
    
    if not api_key:
        return generate_prep_questions_fast_fallback(user_data, job_data)
                
    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.5, max_tokens=600, preferred_model="llama-3.3-70b-versatile")
    if not llm:
        return generate_prep_questions_fast_fallback(user_data, job_data)
    
    # Shorter, more focused prompt to reduce timeout risk
    prompt = (
        f"Generate 3 interview questions for a {job_title} role at {job_co}.\n"
        f"Candidate skills: {', '.join(user_data.get('skills', [])[:5])}\n"
        f"Focus on: {', '.join(job_data.get('missing_skills', [])[:2]) if job_data.get('missing_skills') else 'core competencies'}\n\n"
        f"Format:\n1. [Question]\n   → Answer strategy: [1-line hint]\n\n2. [Question]\n   → Answer strategy: [1-line hint]\n\n3. [Question]\n   → Answer strategy: [1-line hint]"
    )
    
    try:
        # Try with timeout wrapper (works on Unix-like systems)
        try:
            with timeout_handler(seconds=8):
                res = llm.invoke(prompt)
                return safe_msg_content(res.content)
        except TimeoutException:
            print(f"[Interview Prep] LLM timeout - using fallback template")
            return generate_prep_questions_fast_fallback(user_data, job_data)
    except Exception as e:
        error_msg = str(e)
        print(f"[Interview Prep] LLM error: {error_msg}")
        
        # Check if it's a timeout-related error
        if any(term in error_msg.lower() for term in ['timeout', 'deadline', '504', 'exceeded']):
            print(f"[Interview Prep] Detected timeout/deadline - using fallback")
            return generate_prep_questions_fast_fallback(user_data, job_data)
        
        # Other errors: also use fallback
        return generate_prep_questions_fast_fallback(user_data, job_data)
