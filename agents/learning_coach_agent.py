"""
agents/learning_coach_agent.py
──────────────────────────────

Skill Gap Learning Coach - Multi-turn conversational learning plan builder.

Features:
  • Identifies skill gaps from user profile vs job requirements
  • Generates personalized learning roadmaps
  • Recommends resources (courses, articles, practice problems)
  • Creates realistic timelines based on experience level
  • Tracks learning progress across conversations
  • Adapts difficulty based on user feedback

Run via Streamlit app under "🎓 Skill Gap Coach" tab.
"""

import os
import json
import signal
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Dict, List, Optional
# NOTE: langchain imports are intentionally lazy (inside methods/classes)
# to avoid slowing down Streamlit startup on every rerun.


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


def generate_learning_coach_fallback_response(skill_gap: str = None, user_message: str = None) -> str:
    """Quick fallback response when LLM is unavailable or times out."""
    if not skill_gap:
        skill_gap = "your target skill"
    
    fallback_responses = {
        "first": f"""Great question! I'm here to help you master {skill_gap}. Let me break down a solid learning strategy for you.

**Understanding Your Starting Point**
First, I need to understand:
1. What's your current level with {skill_gap}? (Beginner/Intermediate/Advanced)
2. How many hours per week can you dedicate to learning?
3. What's your learning preference? (Courses, books, hands-on projects, combo?)

**Why This Matters**
Most people fail at learning because they jump straight into advanced concepts. Instead, we'll follow a proven 3-phase approach:

**Phase 1: Foundations** (Weeks 1-2)
- Understand core concepts and terminology
- Complete 2-3 foundational resources
- Practice 5-10 basic problems

**Phase 2: Application** (Weeks 3-4)
- Build a real project using what you learned
- Solve medium-difficulty problems
- Join community discussions

**Phase 3: Mastery** (Weeks 5+)
- Deep dive into advanced patterns
- Contribute to open source
- Teach others or mentor

**Recommended Resources for {skill_gap}**
- Courses: Udemy, Coursera, Frontend Masters (depending on topic)
- Books: "System Design Interview", "CLRS" (for algorithms)
- Practice: LeetCode, HackerRank, GitHub
- Communities: Reddit, Discord, Twitter communities

**Your Timeline**
- With 5 hours/week: 8-12 weeks to intermediate
- With 10 hours/week: 4-6 weeks to intermediate

What's your availability, and which learning style works best for you? That'll help me create a personalized plan!""",
        "followup": f"""Perfect! Based on what you've shared, here's your personalized learning path for {skill_gap}:

**Week 1-2: Core Concepts**
- Start with fundamentals through [Course/Resource]
- Complete 3 practice exercises daily
- Set up your development environment

**Week 3-4: Hands-On Project**
- Build a small project applying these concepts
- Review similar implementations online
- Document your learnings

**Week 5+: Mastery & Interview Prep**
- Study advanced patterns
- Practice interview questions
- Prepare STAR stories showing {skill_gap} expertise

**Daily Checklist**
☐ Review one concept (15 min)
☐ Complete practice problems (30 min)  
☐ Build/experiment (30 min)
☐ Reflect and document learnings (15 min)

**Success Metrics**
- Can explain {skill_gap} to someone unfamiliar with it
- Can solve medium-difficulty problems
- Can discuss trade-offs and design decisions
- Can share a project/portfolio piece

What would you like to focus on first? I can also generate a specific project spec or micro-drill to accelerate your learning!"""
    }
    
    if len((skill_gap or "").split()) > 0 and not user_message:
        return fallback_responses["first"]
    else:
        return fallback_responses.get("followup", fallback_responses["first"])


class SkillGapLearningCoach:
    """Multi-turn conversational learning coach for skill gaps."""

    def __init__(self, api_key: str = None, model: str = "claude-3-5-sonnet-20241022"):
        """Initialize the learning coach with Groq or fallback LLM."""
        from utils.helpers import get_groq_or_fallback_llm
        self.api_key = api_key or os.getenv("GROQ_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("GEMINI_API_KEY", "")
        self.model = model
        self.llm = get_groq_or_fallback_llm(api_key=self.api_key, temperature=0.7, max_tokens=2000, preferred_model="llama-3.3-70b-versatile")
        self.conversation_history: List[Dict] = []

    def build_system_prompt(self, user_profile: Dict, target_role: Optional[str] = None) -> str:
        """Build the coach's system prompt with user context."""
        
        skills = ", ".join(user_profile.get("skills", [])) or "not specified"
        exp_years = user_profile.get("experience", 0)
        
        target_role_text = f"Target Role: {target_role}" if target_role else "No specific role"
        
        return f"""You are an expert learning coach specializing in technical skill development and career progression.

═════════════════════════════════════════
LEARNER PROFILE
═════════════════════════════════════════
- Current Skills: {skills}
- Experience: {exp_years} years
- {target_role_text}

═════════════════════════════════════════
YOUR ROLE
═════════════════════════════════════════
You are a patient, encouraging mentor who helps learners:
1. Identify specific skill gaps
2. Break down complex topics into digestible chunks
3. Recommend actionable learning resources
4. Create realistic timelines
5. Track progress and adapt the plan
6. Answer clarifying questions about learning strategies

═════════════════════════════════════════
GUIDELINES
═════════════════════════════════════════
- Be conversational and empathetic
- Ask clarifying questions (learning style, time commitment, preferred resources)
- Provide specific, actionable recommendations (not generic advice)
- Structure learning paths as: Foundations → Intermediate → Advanced
- Include practice problems, real-world projects, and assessment points
- For timelines: Assume 5-10 hours/week study. Adjust based on user constraints
- Reference only realistic resources (popular courses, platforms, books)
- Acknowledge that learning is non-linear; celebrate small wins

═════════════════════════════════════════
CONVERSATION FLOW
═════════════════════════════════════════
Turn 1: Listen to the user's weakness → Summarize & ask clarifying questions
Turn 2+: Build personalized learning plan → Refine based on feedback
Always offer: Timeline, resources, practice problems, milestones, success metrics

START HERE: Ask the learner what specific skill they want to improve and why."""

    def chat(
        self,
        user_message: str,
        user_profile: Dict,
        target_role: Optional[str] = None,
        skill_gap: Optional[str] = None,
    ) -> str:
        """
        Send a message to the learning coach and get a response.
        
        Args:
            user_message: User's question or statement
            user_profile: Dict with keys: skills, experience, role
            target_role: Optional specific role for context
            skill_gap: Optional skill gap to focus on (e.g., "System Design")
        
        Returns:
            Coach's response as a string
        """
        
        if not self.api_key or not self.llm:
            mock_responses = [
                f"I noticed you want to improve in {skill_gap or 'this area'}. To master this effectively, I recommend a 3-step approach:\n\n1. **Foundations**: Start with the core concepts and official documentation.\n2. **Practical Application**: Build a dedicated mini-project focusing specifically on these patterns.\n3. **Advanced Edge Cases**: Study common failure modes and optimization techniques.\n\nHow much time can you dedicate to this each week?",
                "That makes complete sense. Given your background, let's break this down into a 2-week roadmap. For Week 1, focus entirely on understanding the architecture and completing 3 practice exercises. For Week 2, implement a working prototype. Would you like me to recommend specific courses or books for Week 1?",
                "Excellent dedication! Here are top curated resources to accelerate your journey:\n\n- **Course**: Advanced Engineering Patterns (Coursera / Udemy)\n- **Book**: Designing Data-Intensive Applications\n- **Practice**: Implement a clean-room version of the module on your GitHub.\n\nLet me know when you complete the first milestone!"
            ]
            turn_idx = len(self.conversation_history) // 2
            assistant_response = mock_responses[min(turn_idx, len(mock_responses) - 1)] + "\n\n*(Note: Displaying simulated learning coach response due to missing ANTHROPIC_API_KEY)*"

            if skill_gap and not self.conversation_history:
                enhanced_message = f"I'm weak in {skill_gap}. {user_message}"
            else:
                enhanced_message = user_message

            self.conversation_history.append({
                "role": "user",
                "content": enhanced_message,
                "timestamp": datetime.now().isoformat()
            })
            self.conversation_history.append({
                "role": "assistant",
                "content": assistant_response,
                "timestamp": datetime.now().isoformat()
            })
            return assistant_response

        # Build system prompt with user context
        system_prompt = self.build_system_prompt(user_profile, target_role)
        
        # If skill gap specified, add it to the first message
        if skill_gap and not self.conversation_history:
            enhanced_message = f"I'm weak in {skill_gap}. {user_message}"
        else:
            enhanced_message = user_message

        # Lazy import — only loaded when coach is actually used
        from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

        # Build message list for API call
        messages = [
            SystemMessage(content=system_prompt),
        ]

        # Add conversation history
        for turn in self.conversation_history:
            if turn["role"] == "user":
                messages.append(HumanMessage(content=turn["content"]))
            else:
                messages.append(AIMessage(content=turn["content"]))

        # Add current user message
        messages.append(HumanMessage(content=enhanced_message))

        try:
            # Call Claude API
            response = self.llm.invoke(messages)
            from utils.helpers import safe_msg_content
            assistant_response = safe_msg_content(response.content)

            # Store in conversation history
            self.conversation_history.append({
                "role": "user",
                "content": enhanced_message,
                "timestamp": datetime.now().isoformat()
            })
            self.conversation_history.append({
                "role": "assistant",
                "content": assistant_response,
                "timestamp": datetime.now().isoformat()
            })

            return assistant_response

        except Exception as e:
            mock_responses = [
                f"I noticed you want to improve in {skill_gap or 'this area'}. To master this effectively, I recommend a 3-step approach:\n\n1. **Foundations**: Start with the core concepts and official documentation.\n2. **Practical Application**: Build a dedicated mini-project focusing specifically on these patterns.\n3. **Advanced Edge Cases**: Study common failure modes and optimization techniques.\n\nHow much time can you dedicate to this each week?",
                "That makes complete sense. Given your background, let's break this down into a 2-week roadmap. For Week 1, focus entirely on understanding the architecture and completing 3 practice exercises. For Week 2, implement a working prototype. Would you like me to recommend specific courses or books for Week 1?",
                "Excellent dedication! Here are top curated resources to accelerate your journey:\n\n- **Course**: Advanced Engineering Patterns (Coursera / Udemy)\n- **Book**: Designing Data-Intensive Applications\n- **Practice**: Implement a clean-room version of the module on your GitHub.\n\nLet me know when you complete the first milestone!"
            ]
            turn_idx = len(self.conversation_history) // 2
            assistant_response = mock_responses[min(turn_idx, len(mock_responses) - 1)] + f"\n\n*(Note: Displaying simulated learning coach response due to API error/missing key: {str(e).splitlines()[0]})*"

            self.conversation_history.append({
                "role": "user",
                "content": enhanced_message,
                "timestamp": datetime.now().isoformat()
            })
            self.conversation_history.append({
                "role": "assistant",
                "content": assistant_response,
                "timestamp": datetime.now().isoformat()
            })
            return assistant_response

    def reset_conversation(self) -> None:
        """Clear conversation history for a fresh start."""
        self.conversation_history = []
        if hasattr(self, 'milestones'):
            del self.milestones

    def get_history(self) -> List[Dict]:
        """Return full conversation history."""
        return self.conversation_history

    def export_learning_plan(self) -> str:
        """Extract and format the learning plan from conversation history."""
        if len(self.conversation_history) < 2:
            return "No learning plan generated yet. Start the conversation!"

        # Use the last assistant response as the main plan
        last_response = self.conversation_history[-1].get("content", "")
        return f"📚 **Your Learning Plan**\n\n{last_response}"

    def get_milestones(self, skill_gap: str) -> List[Dict]:
        """Get or initialize default learning milestones for the skill gap."""
        if not hasattr(self, 'milestones') or getattr(self, 'current_skill_gap', None) != skill_gap:
            self.current_skill_gap = skill_gap
            self.milestones = [
                {"title": f"Understand core {skill_gap} architecture & trade-offs", "completed": False},
                {"title": f"Complete 2 foundational tutorials/articles on {skill_gap}", "completed": False},
                {"title": f"Build a hands-on proof of concept / micro-drill", "completed": False},
                {"title": f"Pass the diagnostic knowledge check quiz", "completed": False},
                {"title": f"Prepare STAR interview stories featuring {skill_gap}", "completed": False},
            ]
        return self.milestones

    def toggle_milestone(self, idx: int) -> None:
        """Toggle completion status of a milestone."""
        if hasattr(self, 'milestones') and 0 <= idx < len(self.milestones):
            self.milestones[idx]["completed"] = not self.milestones[idx]["completed"]

    def generate_project_scaffold(self, skill_gap: str, user_profile: Dict) -> str:
        """Generate a complete hands-on project specification to master the skill gap."""
        if not self.api_key or not self.llm:
            return f"### 🚀 Project Spec: {skill_gap} Masterclass\n\n**Goal**: Build a production-grade micro-service demonstrating core {skill_gap} principles.\n\n**Architecture**:\n- API Gateway\n- Cache Layer\n- Worker Queue\n\n**Steps**:\n1. Initialize repository\n2. Implement core business logic\n3. Add unit tests"
            
        prompt = f"""You are a Staff Engineer designing a capstone project for a candidate mastering '{skill_gap}'.
Candidate Experience: {user_profile.get('experience', 0)} years.
Target Role: {user_profile.get('role', 'Software Engineer')}.

Output a fully structured, production-grade Project Specification in Markdown:
1. **Project Title & Executive Summary**
2. **System Architecture Diagram** (Use clean mermaid syntax)
3. **Directory Structure & Tech Stack**
4. **Step-by-Step Implementation Guide** (Phase 1: Setup, Phase 2: Core Logic, Phase 3: Advanced Edge Cases & Testing)
5. **Verification & Success Metrics** (How to prove it works in an interview)"""
        try:
            res = self.llm.invoke(prompt)
            from utils.helpers import safe_msg_content
            return safe_msg_content(res.content)
        except Exception as e:
            return f"### 🚀 Project Spec: {skill_gap} Masterclass\n*(Simulated due to API error: {e})*\n\n**Goal**: Build a production-grade micro-service demonstrating core {skill_gap} principles."

    def generate_micro_drill(self, skill_gap: str) -> str:
        """Generate a 15-minute hands-on micro-drill or mental model exercise."""
        if not self.api_key or not self.llm:
            return f"### ⚡ 15-Minute Micro-Drill: {skill_gap}\n\n**Scenario**: You have a sudden traffic spike and need to optimize your {skill_gap} implementation.\n**Action**: Write down 3 immediate bottlenecks you would check first and explain why."
            
        prompt = f"""You are an elite technical mentor. Create a high-impact, 15-minute 'Micro-Drill' for mastering '{skill_gap}'.
The drill must be actionable immediately without setting up a heavy local environment.

Structure:
1. **⚡ The 15-Minute Challenge**: A specific, highly targeted problem or mental model scenario.
2. **🛠️ Action Plan**: 3 concrete steps the user can execute right now (e.g. reviewing a specific pattern, writing a 20-line script, or drafting an architecture tradeoff table).
3. **💡 Expert Mental Model**: A core rule-of-thumb Staff Engineers use when dealing with {skill_gap}."""
        try:
            res = self.llm.invoke(prompt)
            from utils.helpers import safe_msg_content
            return safe_msg_content(res.content)
        except Exception as e:
            return f"### ⚡ 15-Minute Micro-Drill: {skill_gap}\n*(Simulated due to API error: {e})*\n\n**Scenario**: You have a sudden traffic spike and need to optimize your {skill_gap} implementation."

    def generate_knowledge_check(self, skill_gap: str) -> str:
        """Generate an interactive 3-question quiz to test understanding."""
        if not self.api_key or not self.llm:
            return f"### 🧠 Knowledge Check: {skill_gap}\n\n**Q1**: What is the primary trade-off when implementing {skill_gap}?\n- A) Latency vs Throughput\n- B) Consistency vs Availability\n\n*(Answer: Depends on the exact architecture, but typically trade-offs involve complexity vs performance)*"
            
        prompt = f"""You are an expert technical examiner. Create a 3-question diagnostic quiz for '{skill_gap}'.
Format:
- Question 1: Fundamental Concept (Multiple Choice)
- Question 2: Architectural Trade-off (Scenario-based)
- Question 3: Common Pitfall / Debugging (Code or Config inspection)

Provide the questions clearly, followed by an 'Answers & Explanations' section collapsible or clearly separated at the bottom."""
        try:
            res = self.llm.invoke(prompt)
            from utils.helpers import safe_msg_content
            return safe_msg_content(res.content)
        except Exception as e:
            return f"### 🧠 Knowledge Check: {skill_gap}\n*(Simulated due to API error: {e})*\n\n**Q1**: What is the primary trade-off when implementing {skill_gap}?"



# Standalone function for quick initialization
def create_learning_coach(api_key: str = None) -> SkillGapLearningCoach:
    """Factory function to create a learning coach."""
    return SkillGapLearningCoach(api_key=api_key)
