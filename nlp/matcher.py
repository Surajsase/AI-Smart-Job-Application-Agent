"""
nlp/matcher.py
───────────────
Matches user skills against job requirements using NLP techniques:
  1. Exact set-intersection scoring (fast baseline)
  2. TF-IDF cosine similarity on skill strings (semantic bonus)
  3. Experience-level boost

Returns a ranked list of jobs with per-job match metadata.
"""

import re
from datetime import datetime, timezone
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np


# ── Text normalisation ───────────────────────────────────────────────────────

def _normalise(skill: str) -> str:
    """Lower-case, strip punctuation, normalise common aliases."""
    ALIASES = {
        "js"        : "javascript",
        "ts"        : "typescript",
        "py"        : "python",
        "ml"        : "machine learning",
        "dl"        : "deep learning",
        "k8s"       : "kubernetes",
        "tf"        : "tensorflow",
        "nodejs"    : "node.js",
        "node js"   : "node.js",
        "reactjs"   : "react",
        "vuejs"     : "vue",
    }
    s = skill.lower().strip()
    s = re.sub(r"[^a-z0-9\.\+#\s]", "", s)
    s = s.strip()
    return ALIASES.get(s, s)


def normalise_skills(skills: list[str]) -> set[str]:
    """Return a normalised set of skill strings."""
    return {_normalise(s) for s in skills if s.strip()}


ROLE_FAMILY_MAP = {
    "ml engineer": {"machine learning engineer", "data scientist", "ai engineer", "ml"},
    "ai engineer": {"machine learning engineer", "data scientist", "ai engineer", "artificial intelligence"},
    "data scientist": {"machine learning engineer", "data analyst", "ai engineer", "data scientist"},
    "software engineer": {"backend engineer", "frontend engineer", "full stack engineer", "software engineer", "developer", "sde"},
    "mechanical engineer": {"mechanical engineer", "mechanical design", "cad engineer"},
}


def _role_family_bonus(user_target_role: str, job_title: str) -> float:
    u = (user_target_role or "").lower()
    j = (job_title or "").lower()
    if not u or not j:
        return 0.0
    for root, family in ROLE_FAMILY_MAP.items():
        if root in u and any(member in j for member in family):
            return 0.15
    return 0.0


def _role_match_penalty(user_target_role: str, job_title: str) -> float:
    user_role = (user_target_role or "").lower()
    title = (job_title or "").lower()
    if not user_role or not title:
        return 0.0
        
    groups = {
        "ai_ml": ["ai", "ml", "machine learning", "data science", "data scientist", "deep learning", "nlp", "computer vision", "artificial intelligence", "llm", "generative ai"],
        "mechanical": ["mechanical", "cad", "solidworks", "ansys", "automotive", "hvac", "thermodynamics", "manufacturing", "machine design", "mechanical engineer"],
        "ux_design": ["ux", "ui", "design", "designer", "product designer", "figma", "graphic", "interaction"],
        "pm": ["product manager", "pm", "product owner", "scrum master", "project manager"],
        "software": ["software", "developer", "sde", "backend", "frontend", "fullstack", "full stack", "programmer", "web", "python", "java", "javascript", "react", "devops", "cloud", "qa"]
    }
    
    user_groups = set()
    for gname, keywords in groups.items():
        if any(k in user_role for k in keywords):
            user_groups.add(gname)
            
    if "engineer" in user_role and not user_groups:
        user_groups.add("software")
        
    if not user_groups:
        return 0.0
        
    job_groups = set()
    for gname, keywords in groups.items():
        if any(k in title for k in keywords):
            job_groups.add(gname)
            
    if "engineer" in title and not job_groups:
        job_groups.add("software")
        
    if user_groups and job_groups:
        if "ai_ml" in user_groups and "software" in job_groups:
            return 0.0
        if "software" in user_groups and "ai_ml" in job_groups:
            return 0.0
            
        if not (user_groups & job_groups):
            return 0.45
            
    return 0.0


def _recency_score(posted_at: str) -> float:
    if not posted_at:
        return 0.01
    try:
        clean = posted_at.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        days_old = max(0, (datetime.now(timezone.utc) - dt).days)
        if days_old <= 3:
            return 0.05
        if days_old <= 7:
            return 0.035
        if days_old <= 21:
            return 0.02
        return 0.0
    except Exception:
        return 0.01


# ── Core scoring function ─────────────────────────────────────────────────────

def score_match(user_skills: list[str],
                job_skills: list[str],
                job_description: str = "",
                user_experience: int = 0,
                user_target_role: str = "",
                job_title: str = "",
                posted_at: str = "",
                job_min_experience: int = 0,
                skill_weights: dict = None,
                feedback_weights: dict = None) -> dict:
    """
    Compute a composite match score (0.0 – 1.0) for one job.

    Returns a dict with:
      score          – final composite score
      matched_skills – skills the user has that the job needs
      missing_skills – skills the job needs that the user lacks
      exact_score    – raw set-intersection ratio
      semantic_score – TF-IDF cosine similarity bonus
    """
    user_set = normalise_skills(user_skills)
    job_set  = normalise_skills(job_skills)

    # ── 1. Exact intersection ────────────────────────────────────────────
    matched = user_set & job_set
    missing = job_set - user_set

    weights = {}
    if skill_weights:
        weights = {_normalise(k): float(v) for k, v in skill_weights.items()}
    if feedback_weights:
        for k, v in feedback_weights.items():
            nk = _normalise(k)
            weights[nk] = weights.get(nk, 1.0) + float(v)

    if len(job_set) == 0:
        exact_score = 0.5   # no requirements listed → neutral
    else:
        if weights:
            total_weight = sum(max(0.1, weights.get(s, 1.0)) for s in job_set)
            matched_weight = sum(max(0.1, weights.get(s, 1.0)) for s in matched)
            exact_score = matched_weight / max(total_weight, 0.001)
        else:
            exact_score = len(matched) / len(job_set)

    # ── 2. Semantic similarity via TF-IDF ────────────────────────────────
    semantic_score = 0.0
    user_text = " ".join(sorted(user_set))
    job_text  = " ".join(sorted(job_set)) + " " + (job_description or "")

    if user_text.strip() and job_text.strip():
        try:
            vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
            tfidf = vec.fit_transform([user_text, job_text])
            semantic_score = float(cosine_similarity(tfidf[0], tfidf[1])[0][0])
        except Exception:
            semantic_score = 0.0

    # ── 3. Experience boost (small) ───────────────────────────────────────
    # Up to 5 % extra for candidates with ≥ 5 years of experience
    exp_boost = min(user_experience / 100, 0.05)
    recency_boost = _recency_score(posted_at)
    role_family_boost = _role_family_bonus(user_target_role, job_title)
    seniority_penalty = 0.0
    if job_min_experience and user_experience < job_min_experience:
        seniority_penalty = min(0.08, (job_min_experience - user_experience) * 0.02)
    role_penalty = _role_match_penalty(user_target_role, job_title)

    # ── 4. Composite score ────────────────────────────────────────────────
    # Weights: exact 58 %, semantic 28 %, and other boosts/penalties
    composite = (
        (exact_score * 0.58)
        + (semantic_score * 0.28)
        + exp_boost
        + recency_boost
        + role_family_boost
        - seniority_penalty
        - role_penalty
    )
    composite = round(max(0.0, min(composite, 1.0)), 4)

    return {
        "score"         : composite,
        "matched_skills": sorted(matched),
        "missing_skills": sorted(missing),
        "exact_score"   : round(exact_score, 4),
        "semantic_score": round(semantic_score, 4),
        "recency_boost" : round(recency_boost, 4),
        "role_family_boost": round(role_family_boost, 4),
        "seniority_penalty": round(seniority_penalty, 4),
        "role_penalty"  : round(role_penalty, 4),
        "explanation": {
            "exact": round(exact_score, 4),
            "semantic": round(semantic_score, 4),
            "experience_boost": round(exp_boost, 4),
            "recency_boost": round(recency_boost, 4),
            "role_family_boost": round(role_family_boost, 4),
            "seniority_penalty": round(seniority_penalty, 4),
            "role_penalty": round(role_penalty, 4),
        },
    }


# ── Batch ranking ─────────────────────────────────────────────────────────────

def rank_jobs(user_skills: list[str],
              jobs: list[dict],
              user_experience: int = 0,
              top_n: int = 20,
              user_target_role: str = "",
              skill_weights: dict = None,
              feedback_weights: dict = None) -> list[dict]:
    """
    Score and rank a list of job dicts.

    Each job dict must have: required_skills (list), description (str).
    Returns the top_n jobs sorted by match score descending,
    each enriched with: match_score, matched_skills, missing_skills.
    """
    scored = []
    for job in jobs:
        result = score_match(
            user_skills    = user_skills,
            job_skills     = job.get("required_skills", []),
            job_description= job.get("description", ""),
            user_experience= user_experience,
            user_target_role=user_target_role,
            job_title=job.get("title", ""),
            posted_at=job.get("posted_at", ""),
            job_min_experience=int(job.get("min_experience") or 0),
            skill_weights=skill_weights,
            feedback_weights=feedback_weights,
        )
        enriched = {**job, **result}
        scored.append(enriched)

    # Sort descending by score
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_n]


# ── Skill gap summary ──────────────────────────────────────────────────────────

def skill_gap_summary(user_skills: list[str],
                      top_jobs: list[dict]) -> dict:
    """
    Aggregate the most commonly missing skills across top matched jobs.
    Useful for the "What should I learn next?" dashboard widget.
    """
    from collections import Counter
    all_missing: list[str] = []
    for job in top_jobs:
        all_missing.extend(job.get("missing_skills", []))

    counter = Counter(all_missing)
    # Return top 10 missing skills sorted by frequency
    return dict(counter.most_common(10))


def learning_path_from_gaps(gap_dict: dict) -> list[dict]:
    effort_map = {
        "python": "medium",
        "sql": "low",
        "docker": "medium",
        "kubernetes": "high",
        "aws": "high",
        "tensorflow": "high",
        "pytorch": "high",
    }
    path = []
    for i, (skill, freq) in enumerate(gap_dict.items(), 1):
        effort = effort_map.get(skill.lower(), "medium")
        estimate = {"low": "1-2 weeks", "medium": "2-4 weeks", "high": "4-8 weeks"}[effort]
        path.append({
            "step": i,
            "skill": skill,
            "demand_count": freq,
            "effort": effort,
            "eta": estimate,
        })
    return path
