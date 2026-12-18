import statistics
from datetime import datetime, timedelta


def _safe_score(values):
    vals = [float(v) for v in values if v is not None]
    return round(statistics.mean(vals), 2) if vals else 0.0


def _portfolio_analyzer(user: dict) -> dict:
    github = (user.get("github_url") or "").strip()
    skills = user.get("skills", [])
    base = 45
    if github:
        base += 20
    if len(skills) >= 5:
        base += 15
    if user.get("experience", 0) >= 3:
        base += 10
    score = min(base, 95)
    return {
        "project_score": score,
        "strength_projects": ["Has public portfolio link"] if github else ["Skills breadth suggests project exposure"],
        "weak_projects": ["No linked repository evidence"] if not github else [],
        "improvement_suggestions": [
            "Add 2 production-grade case studies with architecture notes",
            "Include testing and deployment details in README",
        ],
    }


def _personality_soft_skill_eval(user_input: str) -> dict:
    text = (user_input or "").strip()
    if not text:
        return {
            "communication_score": 5,
            "confidence_score": 5,
            "personality": "insufficient_data",
            "risk_flags": ["low_response_signal"],
        }
    words = len(text.split())
    comm = 8 if words > 35 else 6 if words > 15 else 5
    conf = 8 if any(k in text.lower() for k in ["built", "led", "improved", "deployed"]) else 6
    return {
        "communication_score": comm,
        "confidence_score": conf,
        "personality": "collaborative_problem_solver" if conf >= 7 else "developing",
        "risk_flags": [],
    }


def _company_fit(user: dict, top_job: dict) -> dict:
    skills = set([s.lower() for s in user.get("skills", [])])
    req = set([s.lower() for s in top_job.get("required_skills", [])])
    overlap = len(skills & req)
    fit = min(95, 40 + overlap * 8)
    return {
        "culture_fit_score": fit,
        "risk": ["limited_company_signal"] if not top_job else [],
        "fit_summary": f"Candidate aligns with {overlap} core role skills for {top_job.get('company', 'target company')}.",
    }


def _learning_plan(user: dict, top_job: dict) -> dict:
    missing = top_job.get("missing_skills", [])[:5] if top_job else []
    return {
        "plan": [
            "Week 1-2: close top skill gaps",
            "Week 3-4: build one role-aligned project",
            "Week 5: mock interviews and system design drills",
        ],
        "skills_to_learn": missing,
        "projects": [
            f"Build a {user.get('role', 'target role')} portfolio project with metrics and deployment.",
            "Add testing, monitoring, and CI/CD to showcase production readiness.",
        ],
    }


def _salary_benchmark(top_job: dict, exp: int) -> tuple:
    base = 60000 + (exp * 10000)
    if "senior" in (top_job.get("title", "") or "").lower():
        base += 20000
    return [base, base + 30000]


class BaseHiringAgent:
    name = "base_agent"

    def run(self, context: dict) -> dict:
        return {}


class PortfolioAnalyzerAgent(BaseHiringAgent):
    name = "portfolio_analyzer"

    def run(self, context: dict) -> dict:
        return _portfolio_analyzer(context.get("candidate", {}))


class PersonalityAgent(BaseHiringAgent):
    name = "personality_soft_skills"

    def run(self, context: dict) -> dict:
        return _personality_soft_skill_eval(context.get("latest_interview_text", ""))


class CompanyFitAgent(BaseHiringAgent):
    name = "company_fit_predictor"

    def run(self, context: dict) -> dict:
        candidate = context.get("candidate", {})
        top_job = context.get("top_job", {})
        return _company_fit(candidate, top_job)


class LearningPathAgent(BaseHiringAgent):
    name = "learning_path_generator"

    def run(self, context: dict) -> dict:
        return _learning_plan(context.get("candidate", {}), context.get("top_job", {}))


class NegotiationAgent(BaseHiringAgent):
    name = "offer_negotiation_agent"

    def run(self, context: dict) -> dict:
        top_job = context.get("top_job", {})
        exp = int(context.get("candidate", {}).get("experience", 0) or 0)
        salary_range = _salary_benchmark(top_job, exp)
        return {
            "salary_range": salary_range,
            "strategy": "Anchor at upper quartile with quantified impact evidence and fallback band.",
            "message": "Based on current market benchmarks and my role impact, I am targeting the upper segment of this range.",
        }


class HiringDecisionAgent(BaseHiringAgent):
    name = "decision_engine"

    def run(self, context: dict) -> dict:
        top_job = context.get("top_job", {})
        portfolio = context.get("agent_outputs", {}).get("portfolio_analyzer", {})
        soft = context.get("agent_outputs", {}).get("personality_soft_skills", {})
        fit = context.get("agent_outputs", {}).get("company_fit_predictor", {})

        technical_score = round((top_job.get("match_score", 0) or 0) * 100, 2)
        communication_score = float(soft.get("communication_score", 0)) * 10
        confidence_score = float(soft.get("confidence_score", 0)) * 10
        project_score = float(portfolio.get("project_score", 0))
        culture_fit = float(fit.get("culture_fit_score", 0))
        overall = _safe_score([technical_score, communication_score, confidence_score, project_score, culture_fit])
        recommendation = "hire" if overall >= 78 else "consider" if overall >= 58 else "reject"
        return {
            "technical_score": technical_score,
            "communication_score": communication_score,
            "confidence_score": confidence_score,
            "project_score": project_score,
            "culture_fit": culture_fit,
            "overall_score": overall,
            "recommendation": recommendation,
        }


class HiringOSOrchestrator:
    def __init__(self, agents=None):
        self.agents = agents or [
            PortfolioAnalyzerAgent(),
            PersonalityAgent(),
            CompanyFitAgent(),
            LearningPathAgent(),
            NegotiationAgent(),
            HiringDecisionAgent(),
        ]

    def run(self, payload: dict) -> dict:
        user = payload.get("candidate", {})
        top_matches = payload.get("job_matches", []) or []
        top_job = top_matches[0] if top_matches else {}
        interview_note = payload.get("latest_interview_text", "")

        context = {
            "candidate": user,
            "job_matches": top_matches,
            "top_job": top_job,
            "latest_interview_text": interview_note,
            "agent_outputs": {},
        }
        for agent in self.agents:
            context["agent_outputs"][agent.name] = agent.run(context)

        portfolio = context["agent_outputs"]["portfolio_analyzer"]
        soft = context["agent_outputs"]["personality_soft_skills"]
        fit = context["agent_outputs"]["company_fit_predictor"]
        career = context["agent_outputs"]["learning_path_generator"]
        negotiation = context["agent_outputs"]["offer_negotiation_agent"]
        evaluation = context["agent_outputs"]["decision_engine"]

        overall = evaluation["overall_score"]
        confidence_score = evaluation["confidence_score"]
        offer_probability = min(95, max(5, int(overall)))
        drop_off_risk = max(5, 80 - int(confidence_score))
        meeting_slots = [
            (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 10:00"),
            (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 14:00"),
            (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d 11:00"),
        ]

        return {
        "stage": "end_to_end_hiring_orchestration",
        "status": "completed",
        "messages": {
            "candidate": f"Your profile is processed for {user.get('role', 'target role')} opportunities.",
            "recruiter": f"Candidate shortlisted with overall score {overall}.",
        },
        "job_matches": top_matches[:10],
        "schedule": {
            "slots": meeting_slots,
            "meeting_link": "https://meet.google.com/new",
        },
        "avatar": {
            "speech": f"Hi {user.get('name', 'Candidate')}, we will now proceed with a role-focused interview.",
            "expression": "neutral",
        },
        "evaluation": evaluation,
        "insights": {
            "strengths": [
                "Role-targeted skill alignment",
                "Structured communication during interview",
            ],
            "weaknesses": portfolio["weak_projects"] + (["Needs deeper role-specific examples"] if evaluation["communication_score"] < 70 else []),
            "personality": soft["personality"],
            "risk_flags": soft["risk_flags"] + fit["risk"],
        },
        "career": career,
        "negotiation": negotiation,
        "predictions": {
            "offer_probability": offer_probability,
            "drop_off_risk": drop_off_risk,
        },
        "integrity": {
            "cheating_risk": "low",
            "flags": [],
        },
        "agent_outputs": context["agent_outputs"],
        "next_action": "run_interview_or_schedule_followup",
    }


def run_hiring_os(payload: dict) -> dict:
    return HiringOSOrchestrator().run(payload)
