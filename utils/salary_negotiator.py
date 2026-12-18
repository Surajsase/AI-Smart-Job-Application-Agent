import os
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from utils.helpers import safe_msg_content, get_groq_or_fallback_llm

def get_hr_response(chat_history: list, user_data: dict, job_context: str, stream: bool = False):
    """Simulates an HR recruiter negotiating salary with the user."""
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        if stream:
            yield "I'm sorry, I cannot negotiate without a valid API key connected."
        else:
            return "I'm sorry, I cannot negotiate without a valid API key connected."
        return

    try:
        llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.1-8b-instant")
        if not llm:
            if stream:
                yield "I'm sorry, I cannot negotiate without a valid API key connected."
            else:
                return "I'm sorry, I cannot negotiate without a valid API key connected."
            return
        
        system_prompt = f"""
You are a tough but polite HR Recruiter negotiating compensation with {user_data['name']} for the {job_context} role.
Their skills are: {user_data.get('skills', [])}.

Your instructions:
- Be realistic. Push back if their counter-offer is extremely high.
- Use their skills against them or for them. (e.g. "You know Python, but we really needed Go...")
- Ask for their justification for a higher salary.
- Keep your response to 2 sentences max. Speak as the recruiter (e.g. "We can't do that, but we can do...")
"""
        messages = [SystemMessage(content=system_prompt)]
        for msg in chat_history:
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            elif msg["role"] == "assistant":
                messages.append(AIMessage(content=msg["content"]))
                
        if stream:
            for chunk in llm.stream(messages):
                yield safe_msg_content(chunk.content)
        else:
            ai_msg = llm.invoke(messages)
            return safe_msg_content(ai_msg.content)
    except Exception as e:
        error_msg = f"System error simulating HR: {str(e)}"
        if stream:
            yield error_msg
        else:
            return error_msg

