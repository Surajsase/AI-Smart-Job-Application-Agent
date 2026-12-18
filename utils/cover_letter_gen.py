import os
from langchain_core.prompts import PromptTemplate
from utils.helpers import safe_msg_content, get_groq_or_fallback_llm

def generate_cover_letter(client_name: str, client_skills: list, company: str, job_title: str, required_skills: list) -> str:
    """Uses LLM to dynamically generate a highly tailored cover letter."""
    
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    
    if not api_key:
        return f"To the Hiring Manager at {company},\n\nI am writing to express my eager interest in the {job_title} position. My background aligns strongly with your required skills: {', '.join(required_skills[:3])}.\n\nThroughout my career, I've developed deep capabilities in {', '.join(client_skills[:3])}. I am excited about the possibility of bringing this expertise to {company}.\n\nThank you for your consideration.\n\nSincerely,\n{client_name}"

    try:
        llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.1-8b-instant")
        if not llm:
            return f"To the Hiring Manager at {company},\n\nI am writing to express my eager interest in the {job_title} position. My background aligns strongly with your required skills: {', '.join(required_skills[:3])}.\n\nThroughout my career, I've developed deep capabilities in {', '.join(client_skills[:3])}. I am excited about the possibility of bringing this expertise to {company}.\n\nThank you for your consideration.\n\nSincerely,\n{client_name}"
        
        prompt = PromptTemplate(
            input_variables=["client_name", "client_skills", "company", "job_title", "required_skills"],
            template="""
You are an expert career consultant writing a professional cover letter on behalf of '{client_name}'.
They are applying to the '{job_title}' role at '{company}'.

The candidate possesses these skills: {client_skills}
The job requires these skills: {required_skills}

Draft a highly professional, compelling, and concise cover letter (approx 3 paragraphs). 
- Hook the reader immediately.
- Explicitly connect the candidate's skills to the specific job requirements.
- Express genuine enthusiasm for {company}.
- Do NOT use wild hallucinated facts (keep it focused on the skills).
- ONLY output the letter text, starting immediately with a professional salutation.
            """
        )
        
        chain = prompt | llm
        result = chain.invoke({
            "client_name": client_name,
            "client_skills": ", ".join(client_skills) if client_skills else "General technical skills",
            "company": company,
            "job_title": job_title,
            "required_skills": ", ".join(required_skills) if required_skills else "the job description listed requirements"
        })
        return safe_msg_content(result.content)
    except Exception as e:
        return f"(Error connecting to AI: {str(e)})\n\nDear Hiring Team at {company},\n..."

