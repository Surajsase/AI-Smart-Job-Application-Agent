"""
agents/scheduling_agent.py
──────────────────────────
An agent dedicated to negotiating meeting times between a candidate (client)
and a recruiter (company).

It can simulate asking the candidate for their available times, asking the 
company for their available times, finding an overlap, and scheduling the meeting.
"""

import os
import json
from datetime import datetime, timedelta
from langgraph.prebuilt import create_react_agent
from langchain_core.prompts import PromptTemplate
from langchain_core.tools import tool
from langchain_anthropic import ChatAnthropic

from database.db import save_meeting

# Simple in-memory mock for conversation state
_conv_state = {
    "client_availability": [],
    "company_availability": [],
    "meeting_scheduled": False,
    "job_id": None,
    "company_messages": []
}

def set_scheduling_context(job_id: int):
    _conv_state["job_id"] = job_id
    _conv_state["client_availability"] = []
    _conv_state["company_availability"] = []
    _conv_state["meeting_scheduled"] = False
    _conv_state["company_messages"] = []

def get_company_messages():
    return _conv_state.get("company_messages", [])

@tool
def ask_client_time(message: str) -> str:
    """
    Simulate asking the candidate (client) for their available times.
    Input: message to send to the client.
    Returns: simulated available time slots from the client.
    """
    slots = [
        (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 10:00"),
        (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 14:00"),
        (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d 11:00")
    ]
    _conv_state["client_availability"] = slots
    return f"Candidate replied: I can do {', '.join(slots)}"

@tool
def ask_company_time(message: str) -> str:
    """
    Simulate asking the recruiter (company) for their available times.
    Input: message to send to the company.
    Returns: simulated available time slots from the company.
    """
    _conv_state["company_messages"].append(message)
    slots = [
        (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 09:00"),
        (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 14:00"),
        (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d 15:00")
    ]
    _conv_state["company_availability"] = slots
    return f"Company replied: We are free at {', '.join(slots)}"

@tool
def confirm_meeting(time_str: str) -> str:
    """
    Confirm the meeting time and save to database.
    Input: the agreed meeting time (YYYY-MM-DD HH:MM).
    Returns: success confirmation string.
    """
    confirm_msg = f"Subject: Interview Confirmation\n\nConfirming interview scheduled for {time_str}. Looking forward to speaking with the team!"
    _conv_state["company_messages"].append(confirm_msg)
    if _conv_state["job_id"]:
        save_meeting(
            application_id=_conv_state["job_id"],
            meeting_time=time_str,
            recruiter_email="hr@company.com",
            notes="Negotiated by AI Scheduling Agent"
        )
    _conv_state["meeting_scheduled"] = True
    return f"SUCCESS: Meeting officially scheduled for {time_str}"

TOOLS = [ask_client_time, ask_company_time, confirm_meeting]

SCHEDULER_PROMPT = """You are an AI Scheduling Agent representing a candidate. Your goal is to secure a 
meeting time between the candidate (client) and the company (recruiter).
You must find a time that works for both. Use your tools to ask both parties for their availability and then confirm the meeting.
CRITICAL: When calling ask_company_time, pass a complete, professional email draft addressed to the company's hiring team as the 'message' argument."""

def build_scheduling_agent():
    from utils.helpers import get_groq_or_fallback_llm
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("API key is not set. Please provide it in the sidebar.")
    
    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.2, max_tokens=1024, preferred_model="llama-3.3-70b-versatile")
    agent = create_react_agent(llm, tools=TOOLS, prompt=SCHEDULER_PROMPT)
    return agent

def run_scheduling_agent(job_id: int, request: str = "Please schedule an interview for this job.") -> str:
    set_scheduling_context(job_id)
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY")
    
    if not api_key:
        import time
        # Run a simulated rule-based Agent since no key is present
        ask_client_time.invoke({"message": "What is your availability candidate?"})
        ask_company_time.invoke({"message": f"Subject: Interview Scheduling Request\n\nHi Hiring Team,\n\nI am the AI Scheduling Agent representing the candidate. The candidate is available on the following dates. Please let us know what times work best for your team."})
        
        client_slots = _conv_state["client_availability"]
        company_slots = _conv_state["company_availability"]
        overlap = set(client_slots).intersection(company_slots)
        
        if overlap:
            best_time = sorted(list(overlap))[0]
        else:
            best_time = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 14:00")
            
        confirmation = confirm_meeting.invoke({"time_str": best_time})
        return f"[Mock Agent Mode] I have asked both parties. {confirmation}"

    try:
        agent = build_scheduling_agent()
        result = agent.invoke({"messages": [("user", request)]})
        return result["messages"][-1].content
    except Exception as e:
        return f"Scheduling Agent error: {str(e)}"

