"""
automation/resume_selector.py
──────────────────────────────
Intelligently selects the best resume from the resumes/ folder
based on TF-IDF similarity to the job description.
"""

import os
import re
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("auto_apply.resume_selector")

RESUMES_DIR = Path("resumes")
RESUMES_DIR.mkdir(exist_ok=True)


def _extract_text_from_pdf(path: str) -> str:
    """Extract raw text from a PDF file."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        return " ".join(page.extract_text() or "" for page in reader.pages)
    except Exception as e:
        logger.warning(f"[ResumeSelector] PDF extract failed for {path}: {e}")
        return ""


def _extract_text_from_docx(path: str) -> str:
    """Extract raw text from a DOCX file."""
    try:
        import docx
        doc = docx.Document(path)
        return " ".join(para.text for para in doc.paragraphs)
    except Exception as e:
        logger.warning(f"[ResumeSelector] DOCX extract failed for {path}: {e}")
        return ""


def _tfidf_similarity(text_a: str, text_b: str) -> float:
    """Compute TF-IDF cosine similarity between two texts."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        texts = [text_a.lower(), text_b.lower()]
        vec = TfidfVectorizer(stop_words="english", max_features=500)
        tfidf = vec.fit_transform(texts)
        score = cosine_similarity(tfidf[0:1], tfidf[1:2])[0][0]
        return float(score)
    except Exception as e:
        logger.warning(f"[ResumeSelector] TF-IDF failed: {e}")
        return 0.0


def get_available_resumes() -> list[dict]:
    """
    Scan the resumes/ directory and return a list of resume file info dicts.
    Returns: [{"path": str, "name": str, "ext": str}, ...]
    """
    supported = {".pdf", ".docx", ".doc"}
    resumes = []
    for f in RESUMES_DIR.iterdir():
        if f.suffix.lower() in supported:
            resumes.append({
                "path": str(f),
                "name": f.stem,
                "ext": f.suffix.lower(),
            })
    if not resumes:
        logger.warning("[ResumeSelector] No resumes found in resumes/ folder!")
    return resumes


def select_best_resume(job: dict, override: str = None) -> Optional[str]:
    """
    Select the best-matching resume file for a given job.

    Args:
        job: Job dict with 'description', 'title', 'required_skills'
        override: If set, return this specific resume filename if it exists

    Returns:
        Absolute path to the best resume file, or None if not found.
    """
    resumes = get_available_resumes()
    if not resumes:
        return None

    # Honor manual override from the UI
    if override:
        for r in resumes:
            if override.lower() in r["path"].lower():
                logger.info(f"[ResumeSelector] Using override resume: {r['path']}")
                return r["path"]

    if len(resumes) == 1:
        return resumes[0]["path"]

    # Build job text corpus for scoring
    job_text_parts = [
        job.get("title", ""),
        job.get("description", ""),
        " ".join(job.get("required_skills", [])),
    ]
    job_text = " ".join(job_text_parts)

    # Score each resume
    scores = []
    for r in resumes:
        if r["ext"] == ".pdf":
            resume_text = _extract_text_from_pdf(r["path"])
        elif r["ext"] in (".docx", ".doc"):
            resume_text = _extract_text_from_docx(r["path"])
        else:
            resume_text = ""

        score = _tfidf_similarity(job_text, resume_text)
        scores.append((r["path"], r["name"], score))
        logger.debug(f"[ResumeSelector] {r['name']}: {score:.3f}")

    # Pick the best
    best = max(scores, key=lambda x: x[2])
    logger.info(f"[ResumeSelector] Selected: {best[1]} (score={best[2]:.3f})")
    return best[0]


def get_resume_text(path: str) -> str:
    """Extract and return text content from a resume file."""
    ext = Path(path).suffix.lower()
    if ext == ".pdf":
        return _extract_text_from_pdf(path)
    elif ext in (".docx", ".doc"):
        return _extract_text_from_docx(path)
    return ""
