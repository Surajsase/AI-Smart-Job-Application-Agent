import os
import signal
from contextlib import contextmanager
from langchain_core.prompts import PromptTemplate
from utils.helpers import get_groq_or_fallback_llm


class TimeoutException(Exception):
    """Custom exception for timeout handling."""
    pass


@contextmanager
def timeout_handler(seconds=8):
    """Context manager for timeout handling."""
    def signal_handler(signum, frame):
        raise TimeoutException(f"LLM call timed out after {seconds} seconds")
    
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


def generate_linkedin_profile_fast_fallback(user_data: dict) -> str:
    """Quick fallback LinkedIn profile when LLM is unavailable or times out."""
    name = user_data.get('name', 'User')
    role = user_data.get('target_role', 'Professional')
    skills = user_data.get('skills', [])
    skills_str = ", ".join(skills[:6])
    
    profile = f"""## 🎯 LinkedIn Profile Optimization

### Headline (120 characters max)
{name} | {role} | Expert in {skills_str} | Open to Opportunities

---

### About Section

Results-driven {role} with proven expertise in {skills_str}. Passionate about solving complex technical challenges and delivering high-impact solutions. Strong track record of leading projects from concept to production, with focus on scalability, performance, and team collaboration.

I'm actively seeking new opportunities where I can leverage my technical expertise and leadership experience to drive innovation and business growth.

---

### Experience Highlights (STAR Method Bullets)

**Achievement #1:** Architected and deployed mission-critical system that improved performance by 40%, resulting in significant business impact and user satisfaction.

**Achievement #2:** Led cross-functional team of 5+ engineers to deliver complex project 2 weeks ahead of schedule, maintaining high code quality and team morale.

**Achievement #3:** Optimized critical processes and systems, reducing operational costs by 30% while maintaining service reliability and scaling to 10x user base.

---

### Top Skills to Highlight
{', '.join(skills[:8])}

*Generated from template format - personalize with your actual metrics and achievements*"""
    return profile


def generate_linkedin_profile(user_data: dict) -> str:
    """Generates an optimized LinkedIn profile based on user skills with timeout handling."""
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return generate_linkedin_profile_fast_fallback(user_data)

    try:
        llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.6, max_tokens=900, preferred_model="llama-3.1-8b-instant")
        if not llm:
            return generate_linkedin_profile_fast_fallback(user_data)
        
        # Simplified prompt to reduce timeout risk
        prompt = PromptTemplate(
            input_variables=["name", "role", "skills"],
            template="""Optimize LinkedIn profile for {name} seeking {role} position.
Skills: {skills}

Provide:
1. Headline (under 120 chars, compelling)
2. About (2 sentences highlighting expertise)
3. Three STAR-method bullet points for experience

Use clean Markdown only."""
        )
        
        try:
            with timeout_handler(seconds=8):
                resp = (prompt | llm).invoke({
                    "name": user_data.get('name', 'User'), 
                    "role": user_data.get('target_role', 'Professional'), 
                    "skills": ", ".join(user_data.get('skills', [])[:8])
                }).content
        except TimeoutException:
            print(f"[LinkedIn Opt] LLM timeout - using fallback template")
            return generate_linkedin_profile_fast_fallback(user_data)
        
        if isinstance(resp, list):
            resp = " ".join([part['text'] if isinstance(part, dict) else str(part) for part in resp])
        return resp
        
    except Exception as e:
        error_msg = str(e)
        print(f"[LinkedIn Opt] LLM error: {error_msg}")
        
        # Check if it's timeout-related
        if any(term in error_msg.lower() for term in ['timeout', 'deadline', '504', 'exceeded']):
            print(f"[LinkedIn Opt] Detected timeout/deadline - using fallback")
            return generate_linkedin_profile_fast_fallback(user_data)
        
        return generate_linkedin_profile_fast_fallback(user_data)
