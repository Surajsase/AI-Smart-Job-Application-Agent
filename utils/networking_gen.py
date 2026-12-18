import os
from langchain_core.prompts import PromptTemplate
from utils.helpers import safe_msg_content, get_groq_or_fallback_llm

def generate_networking_email(sender_name: str, target_company: str, target_person: str, user_role: str) -> str:
    """Uses LLM to draft a cold outreach networking email."""
    
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return f"Subject: Eager to learn about your experience at {target_company}\n\nHi {target_person},\n\nI've been following {target_company}'s engineering work and am highly impressed. As a {user_role}, I'd love to buy you a virtual coffee for 15 mins to hear about your journey there.\n\nThanks,\n{sender_name}"

    try:
        llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.1-8b-instant")
        if not llm:
            return f"Subject: Eager to learn about your experience at {target_company}\n\nHi {target_person},\n\nI've been following {target_company}'s engineering work and am highly impressed. As a {user_role}, I'd love to buy you a virtual coffee for 15 mins to hear about your journey there.\n\nThanks,\n{sender_name}"
        
        prompt = PromptTemplate(
            input_variables=["sender_name", "target_company", "target_person", "user_role"],
            template="""
You are an expert career strategist. Write a highly effective, concise 'Cold Networking / Informational Interview' email from '{sender_name}' who is a '{user_role}'.
They are writing to '{target_person}' who works at '{target_company}'.

Rules:
- Keep it under 150 words.
- Do NOT directly ask for a job or a referral. 
- Ask for a brief 15-minute virtual coffee chat to learn about their career path.
- Include a compelling, professional Subject Line.
- Use a friendly but highly professional tone.
"""
        )
        
        chain = prompt | llm
        result = chain.invoke({
            "sender_name": sender_name,
            "target_company": target_company,
            "target_person": target_person,
            "user_role": user_role
        })
        return safe_msg_content(result.content)
    except Exception as e:
        return f"Error connecting to AI: {str(e)}"

