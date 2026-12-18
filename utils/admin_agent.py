import os
from langchain_core.prompts import PromptTemplate
from utils.helpers import get_groq_or_fallback_llm, safe_msg_content

def draft_intervention_email(client_name: str, company: str, job_title: str, recruiter_email: str, meeting_time: str, action: str) -> str:
    """Uses LLM to draft a delay or cancel email on behalf of the client."""
    
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY")
    # Provide a fallback template if the Admin API key isn't locally set.
    if not api_key:
        return f"To: {recruiter_email}\nSubject: Update regarding interview for {job_title}\n\nHi,\n\nI need to {action} my upcoming interview for {job_title} at {company} scheduled for {meeting_time}. Apologies for the inconvenience.\n\nBest regards,\n{client_name}"

    try:
        llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.1-8b-instant")
        if not llm:
            return f"To: {recruiter_email}\nSubject: Update regarding interview for {job_title}\n\nHi,\n\nI need to {action} my upcoming interview for {job_title} at {company} scheduled for {meeting_time}. Apologies for the inconvenience.\n\nBest regards,\n{client_name}"

        intent = "cancel the interview politely due to unforeseen scheduling impossibilities."
        if action == "delay":
            intent = "request to realistically reschedule the interview to a later date this week due to an unavoidable professional conflict."
            
        prompt = PromptTemplate(
            input_variables=["client_name", "company", "job_title", "meeting_time", "intent"],
            template="""
Draft a highly professional, polite email to a recruiter on behalf of the candidate '{client_name}'.
The candidate is interviewing for the '{job_title}' role at '{company}'.
Their interview is currently scheduled for: '{meeting_time}'.

The specific goal of this email is to: {intent}

Formatting rules:
- Provide a clear subject line starting with 'Subject: '
- Be concise (3-4 sentences max).
- End with a professional sign-off from '{client_name}'.
- ONLY output the email text. Do not include introductory conversational text.
            """
        )
        
        chain = prompt | llm
        result = chain.invoke({
            "client_name": client_name,
            "company": company,
            "job_title": job_title,
            "meeting_time": meeting_time,
            "intent": intent
        })
        return safe_msg_content(result.content)
    except Exception as e:
        return f"Error connecting to AI: {str(e)}\n\nFallback Draft:\nTo: {recruiter_email}\nSubject: Interview Update\n\nI need to {action} our meeting..."


