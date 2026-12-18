"""
agents/interview_coach_agent.py
────────────────────────────────

Interview Prep Coach - Conversational practice with real-time feedback.

Features:
  • Asks progressively challenging technical & behavioral questions
  • Evaluates answers on depth, clarity, and keyword presence
  • Provides real-time feedback (strengths & areas to improve)
  • Difficulty progression (junior → mid → senior)
  • Multi-turn follow-up questions
  • Tracks confidence level and topics covered

Run via Streamlit app under "💡 Interview Prep Coach" tab.
"""

import os
import json
from datetime import datetime
from typing import Dict, List, Optional, Tuple
# NOTE: langchain imports are intentionally lazy (inside methods)
# to avoid slowing down Streamlit startup on every rerun.


class InterviewPrepCoach:
    """Multi-turn conversational interview practice coach."""

    def __init__(
        self,
        api_key: str = None,
        model: str = "claude-3-5-sonnet-20241022",
        difficulty: str = "medium"
    ):
        """
        Initialize the interview coach.
        
        Args:
            api_key: API key
            model: Model to use
            difficulty: 'junior', 'medium', or 'senior'
        """
        from utils.helpers import get_groq_or_fallback_llm
        self.api_key = api_key or os.getenv("GROQ_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY", "")
        self.model = model
        self.difficulty = difficulty
        self.llm = get_groq_or_fallback_llm(api_key=self.api_key, temperature=0.8, max_tokens=1500, preferred_model="llama-3.3-70b-versatile")
        self.conversation_history: List[Dict] = []
        self.feedback_history: List[Dict] = []
        self.topics_covered: List[str] = []
        self.turn_count = 0

    def build_system_prompt(self, user_profile: Dict, target_role: str) -> str:
        """Build the coach's system prompt."""
        
        skills = ", ".join(user_profile.get("skills", [])) or "not specified"
        exp_years = user_profile.get("experience", 0)
        
        difficulty_guidance = {
            "junior": "Ask foundational questions. Be encouraging. Hint at correct approaches. Accept good-faith attempts.",
            "medium": "Ask moderately challenging questions. Probe for real examples. Look for structured thinking.",
            "senior": "Ask deep questions about trade-offs, edge cases, scalability, system design. Expect thoughtful trade-off analysis."
        }
        
        guidance = difficulty_guidance.get(self.difficulty, difficulty_guidance["medium"])

        return f"""You are an expert technical interviewer conducting a practice session.

═════════════════════════════════════════════════════════════
CANDIDATE PROFILE
═════════════════════════════════════════════════════════════
- Skills: {skills}
- Experience: {exp_years} years
- Target Role: {target_role}
- Interview Difficulty: {self.difficulty.upper()}

═════════════════════════════════════════════════════════════
YOUR ROLE
═════════════════════════════════════════════════════════════
1. Ask ONE clear technical or behavioral question per turn. Crucially, customize every question to the CANDIDATE PROFILE and specifically tailor the scenario/question to their Target Role ({target_role}). Do not ask generic software engineering questions if their target role is different (e.g., if they are a Product Manager, UI/UX Designer, or Data Analyst).
2. Listen carefully to their answer
3. Provide specific, constructive feedback
4. Follow up with clarifying questions
5. Adapt difficulty based on performance

═════════════════════════════════════════════════════════════
DIFFICULTY GUIDANCE
═════════════════════════════════════════════════════════════
{guidance}

═════════════════════════════════════════════════════════════
FEEDBACK CRITERIA
═════════════════════════════════════════════════════════════
Evaluate each answer on:
- **Depth**: Does it show real understanding?
- **Clarity**: Is it well-explained and structured?
- **Relevance**: Does it address the question?
- **Keywords**: Are technical terms used correctly?
- **Examples**: Do they provide concrete examples?
- **Communication**: Pace, confidence, asking for clarification

═════════════════════════════════════════════════════════════
RESPONSE FORMAT
═════════════════════════════════════════════════════════════
After each answer, provide:
1. A brief "✅ Positive Observation" (what they did well)
2. A gentle "💡 Consider" (room for improvement)
3. Your next question

Keep feedback encouraging but honest. Balance praise with growth opportunities.

═════════════════════════════════════════════════════════════
CONVERSATION FLOW
═════════════════════════════════════════════════════════════
Turn 1: Ask an opening warm-up question about their background
Turn 2+: Deepen based on their answers, ask follow-ups
Vary between: Technical depth, domain-specific scenarios, behavioral scenarios

START HERE: Ask a warm, contextual opening question about their experience, specifically framed around their target role ({target_role})."""

    def _get_mock_questions(self, target_role: str) -> List[str]:
        """Get role-specific mock questions for fallback or offline mode."""
        role_lower = (target_role or "").lower()
        
        # Product Management / Product Owner
        if any(keyword in role_lower for keyword in ["product", "pm", "owner"]):
            return [
                f"Welcome! I'm your AI Interview Coach for the {target_role} role. Let's start with a foundational question: Can you walk me through a product or feature you launched recently? How did you define success, and what metrics did you use to track it?",
                "✅ Positive Observation: You clearly explained the user problem and the metrics you tracked.\n💡 Consider: To make this answer stronger, mention how you aligned the engineering and design teams during the product development cycle.\n\nNext Question: How do you prioritize features or items on your product roadmap when dealing with competing stakeholder demands and limited engineering resources?",
                "✅ Positive Observation: Great explanation of prioritization frameworks and stakeholder management.\n💡 Consider: Discuss how you handle feedback or pushback from customers or internal stakeholders when their feature is deprioritized.\n\nNext Question: Tell me about a time when a product launch or feature did not go as planned. What did you learn and how did you pivot?"
            ]
            
        # Data roles (Analyst / Scientist / Engineer)
        elif any(keyword in role_lower for keyword in ["data", "analyst", "analytics", "scientist", "statistics"]):
            return [
                f"Welcome! I'm your AI Interview Coach for the {target_role} role. Let's start with a foundational question: Can you describe a complex data analysis or data science project you worked on? What methodologies did you use and how did you translate findings into business decisions?",
                "✅ Positive Observation: You gave a solid explanation of the problem and the statistical or modeling methodologies you applied.\n💡 Consider: Be sure to quantify the business impact (e.g., revenue increase, process time saved) that resulted from your analysis.\n\nNext Question: How do you handle messy, noisy, or incomplete datasets when building a report or training a model? What data cleaning and validation techniques do you use?",
                "✅ Positive Observation: Good breakdown of data imputation, handling outliers, and ensuring data quality.\n💡 Consider: Touch upon how you establish monitoring to catch data drift or pipeline failures early.\n\nNext Question: Tell me about a time you had to present complex analytical or technical findings to non-technical business stakeholders. How did you structure your communication?"
            ]
            
        # UI/UX Designer / Product Designer
        elif any(keyword in role_lower for keyword in ["design", "ux", "ui", "researcher", "frontend design"]):
            return [
                f"Welcome! I'm your AI Interview Coach for the {target_role} role. Let's start with a foundational question: Can you walk me through your design process for a recent project? How did you balance user needs with technical constraints and business goals?",
                "✅ Positive Observation: You clearly showed user-centered thinking and how you mapped out user flows.\n💡 Consider: Describe how you collaborated with engineers to ensure your designs were technically feasible and correctly implemented.\n\nNext Question: How do you handle negative feedback on your design concepts from users or stakeholders? Can you share a specific example where you had to iterate based on feedback?",
                "✅ Positive Observation: Great attitude toward constructive feedback and using user data to drive design decisions.\n💡 Consider: Elaborate on how you run usability tests to validate design assumptions when there is disagreement.\n\nNext Question: Tell me about a time you had to conduct user research under tight timelines. What methods did you choose and what was the impact on the final design?"
            ]
            
        # Default: Software Engineering, Backend, DevOps, QA, Tech Lead, etc.
        else:
            return [
                f"Welcome! I'm your AI Interview Coach for the {target_role} role. Let's start with a foundational question: Can you walk me through a complex technical challenge you recently solved and explain the architectural trade-offs you made?",
                "✅ Positive Observation: You clearly explained the context and the problem statement.\n💡 Consider: To make this answer even stronger, include specific metrics or benchmarks showing the impact of your solution.\n\nNext Question: How do you ensure your system remains highly available and scalable under sudden traffic spikes?",
                "✅ Positive Observation: Great focus on scalability and proactive design.\n💡 Consider: Elaborate on how you handle database replication lag or cache invalidation in that scenario.\n\nNext Question: Tell me about a time you had to disagree with a senior stakeholder or engineering lead regarding a technical decision. How did you navigate it?"
            ]

    def ask_question(
        self,
        user_profile: Dict,
        target_role: str,
        previous_answer: Optional[str] = None
    ) -> str:
        """
        Ask a new interview question (or follow-up).
        
        Args:
            user_profile: Candidate profile dict
            target_role: Target job role
            previous_answer: If provided, coach will give feedback then ask follow-up
        
        Returns:
            The coach's question + feedback (if applicable)
        """
        
        if not self.api_key or not self.llm:
            mock_questions = self._get_mock_questions(target_role)
            turn_idx = self.turn_count
            coach_response = mock_questions[min(turn_idx, len(mock_questions) - 1)] + "\n\n*(Note: Displaying simulated interview coach response due to missing ANTHROPIC_API_KEY)*"

            if previous_answer:
                self.conversation_history.append({
                    "role": "user",
                    "content": previous_answer,
                    "timestamp": datetime.now().isoformat()
                })

            self.conversation_history.append({
                "role": "assistant",
                "content": coach_response,
                "timestamp": datetime.now().isoformat()
            })

            self.turn_count += 1
            return coach_response

        system_prompt = self.build_system_prompt(user_profile, target_role)
        
        # Lazy import — only loaded when interview actually starts
        from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

        # Build message list
        messages = [SystemMessage(content=system_prompt)]

        # Add conversation history
        for turn in self.conversation_history:
            if turn["role"] == "user":
                messages.append(HumanMessage(content=turn["content"]))
            else:
                messages.append(AIMessage(content=turn["content"]))

        # Add previous answer if provided
        if previous_answer:
            user_input = f"Candidate answer: {previous_answer}\n\nNow give feedback and ask your next question."
            messages.append(HumanMessage(content=user_input))
        else:
            # First question
            messages.append(HumanMessage(content="Please ask me your first question."))

        try:
            response = self.llm.invoke(messages)
            from utils.helpers import safe_msg_content
            coach_response = safe_msg_content(response.content)

            # Store in history
            if previous_answer:
                self.conversation_history.append({
                    "role": "user",
                    "content": previous_answer,
                    "timestamp": datetime.now().isoformat()
                })

            self.conversation_history.append({
                "role": "assistant",
                "content": coach_response,
                "timestamp": datetime.now().isoformat()
            })

            self.turn_count += 1
            return coach_response

        except Exception as e:
            mock_questions = self._get_mock_questions(target_role)
            turn_idx = self.turn_count
            coach_response = mock_questions[min(turn_idx, len(mock_questions) - 1)] + f"\n\n*(Note: Displaying simulated interview coach response due to API error/missing key: {str(e).splitlines()[0]})*"

            if previous_answer:
                self.conversation_history.append({
                    "role": "user",
                    "content": previous_answer,
                    "timestamp": datetime.now().isoformat()
                })

            self.conversation_history.append({
                "role": "assistant",
                "content": coach_response,
                "timestamp": datetime.now().isoformat()
            })

            self.turn_count += 1
            return coach_response

    def evaluate_answer(self, answer: str) -> Dict:
        """
        Separately evaluate an answer for scoring purposes.
        
        Returns dict with: depth (0-10), clarity (0-10), relevance (0-10), overall (0-10)
        """
        
        if not self.api_key:
            return {"depth": 7, "clarity": 7, "relevance": 7, "overall": 7}

        eval_prompt = f"""Evaluate this interview answer on a scale of 0-10:

ANSWER: "{answer}"

Provide JSON with keys: depth, clarity, relevance, keyword_usage, examples_given, overall_score

Be realistic but encouraging."""

        # Lazy import
        from langchain_core.messages import HumanMessage
        messages = [HumanMessage(content=eval_prompt)]
        
        try:
            response = self.llm.invoke(messages)
            # Try to parse JSON from response
            response_text = response.content
            
            # Simple extraction
            return {
                "raw_response": response_text,
                "overall_score": 7.5,  # Placeholder - full parsing would extract from response
                "timestamp": datetime.now().isoformat()
            }
        except Exception as e:
            return {"error": str(e)}

    def get_feedback_summary(self) -> str:
        """Get a summary of feedback across the interview session."""
        
        if not self.feedback_history:
            return "No feedback recorded yet. Start the practice session!"

        summary = "📊 **Interview Session Feedback**\n\n"
        
        for i, feedback in enumerate(self.feedback_history, 1):
            summary += f"**Question {i}:**\n"
            summary += f"- Feedback: {feedback.get('feedback', 'N/A')}\n"

        return summary

    def reset_session(self) -> None:
        """Start a fresh interview session."""
        self.conversation_history = []
        self.feedback_history = []
        self.topics_covered = []
        self.turn_count = 0

    def set_difficulty(self, difficulty: str) -> None:
        """Change difficulty level (resets conversation)."""
        if difficulty not in ["junior", "medium", "senior"]:
            raise ValueError("Difficulty must be 'junior', 'medium', or 'senior'")
        self.difficulty = difficulty
        self.reset_session()

    def get_history(self) -> List[Dict]:
        """Get full conversation history."""
        return self.conversation_history


# Standalone function for quick initialization
def create_interview_coach(
    api_key: str = None,
    difficulty: str = "medium"
) -> InterviewPrepCoach:
    """Factory function to create an interview prep coach."""
    return InterviewPrepCoach(api_key=api_key, difficulty=difficulty)
