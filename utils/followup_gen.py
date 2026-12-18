import os
from langchain_core.prompts import PromptTemplate
from utils.helpers import safe_msg_content, get_groq_or_fallback_llm

def generate_followup(user_name: str, company: str, job_title: str, days_waiting: int) -> str:
    """Generates a professional follow-up email after a set number of days waiting."""
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return f"Hi {company} Hiring Team,\n\nI'm checking in on the {job_title} role since {days_waiting} days have passed.\n\nThanks,\n{user_name}"

    try:
        llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.1-8b-instant")
        if not llm:
            return f"Hi {company} Hiring Team,\n\nI'm checking in on the {job_title} role since {days_waiting} days have passed.\n\nThanks,\n{user_name}"
        prompt = PromptTemplate(
            input_variables=["user_name", "company", "job_title", "days_waiting"],
            template="""
You are an expert career advisor. Write a concise, professional follow-up email for '{user_name}' who applied or interviewed for '{job_title}' at '{company}'.
It has been {days_waiting} days since their last communication.

Rules:
- If days_waiting < 7, be very gentle and brief.
- If days_waiting >= 7 and <= 14, be direct and express continued high interest.
- If days_waiting > 14, ask for a final status update to close the loop.
- Output ONLY the email body and subject line.
"""
        )
        result = (prompt | llm).invoke({
            "user_name": user_name, "company": company, "job_title": job_title, "days_waiting": days_waiting
        })
        return safe_msg_content(result.content)
    except Exception as e:
        return f"Error: {e}"

