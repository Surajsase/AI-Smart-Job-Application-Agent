"""
utils/helpers.py
─────────────────
Small utility functions used across multiple modules.
Keeps other files clean by centralising common operations.
"""

import re
import json
import hashlib
from datetime import datetime
from pathlib import Path


# ── Text utilities ────────────────────────────────────────────────────────────

def truncate(text: str, max_chars: int = 300) -> str:
    """Truncate text to max_chars and append '…' if cut."""
    if not text:
        return ""
    text = text.strip()
    return text[:max_chars] + "…" if len(text) > max_chars else text


def slugify(text: str) -> str:
    """Convert a string to a URL-safe slug."""
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"[\s]+", "-", text)
    return text


def parse_skills_input(raw: str) -> list[str]:
    """
    Parse a comma-separated or newline-separated skills string
    entered by the user in the UI.
    Returns a cleaned list of non-empty strings.
    """
    skills = re.split(r"[,\n]+", raw)
    return [s.strip() for s in skills if s.strip()]


# ── Score formatting ──────────────────────────────────────────────────────────

def score_to_label(score: float) -> tuple[str, str]:
    """
    Convert a 0–1 match score to a human label and colour hex.
    Returns: (label, hex_colour)
    """
    if score >= 0.80:
        return "Excellent", "#22c55e"
    elif score >= 0.60:
        return "Good", "#84cc16"
    elif score >= 0.40:
        return "Fair", "#f59e0b"
    else:
        return "Low", "#ef4444"


def score_to_stars(score: float, max_stars: int = 5) -> str:
    """Represent a score as a star string, e.g. '★★★☆☆'."""
    filled = round(score * max_stars)
    return "★" * filled + "☆" * (max_stars - filled)


# ── Date / time utilities ─────────────────────────────────────────────────────

def friendly_date(iso_str: str) -> str:
    """Convert ISO datetime string to friendly format like 'Apr 9, 2026'."""
    if not iso_str:
        return "Unknown"
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except ValueError:
        return str(iso_str)[:10]


def now_iso() -> str:
    """Return current datetime as ISO string."""
    return datetime.now().isoformat(timespec="seconds")


# ── Hashing (for deduplication) ───────────────────────────────────────────────

def job_fingerprint(title: str, company: str) -> str:
    """Create a short hash to identify a job uniquely."""
    raw = f"{title.lower().strip()}|{company.lower().strip()}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]


# ── JSON safe load ────────────────────────────────────────────────────────────

def safe_json_load(text: str, fallback=None):
    """Parse JSON string without raising; returns fallback on error."""
    try:
        return json.loads(text)
    except Exception:
        return fallback if fallback is not None else {}


# ── Environment helpers ───────────────────────────────────────────────────────

def load_env() -> None:
    """Load .env file if python-dotenv is available."""
    try:
        from dotenv import load_dotenv
        env_path = Path(__file__).parent.parent / ".env"
        if env_path.exists():
            load_dotenv(env_path, override=True)
    except ImportError:
        pass   # dotenv not installed → rely on actual env vars


def safe_msg_content(content) -> str:
    """
    Ensures LangChain message content is always a string.
    Handles Union[str, List[Union[str, Dict]]].
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join([
            str(c.get("text", c)) if isinstance(c, dict) else str(c)
            for c in content
        ])
    return str(content) if content is not None else ""


try:
    from langchain_core.runnables import Runnable
except ImportError:
    Runnable = object

class ResilientFallbackLLM(Runnable):
    """
    A robust execution-level proxy wrapper that handles dynamic LLM failovers
    and self-healing model upgrades at invocation/stream runtime.
    """
    def __init__(self, api_key=None, temperature=0.7, max_tokens=2048, preferred_model=None):
        self.api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.preferred_model = preferred_model
        self._llms = []
        self._init_llms()

    def _init_llms(self):
        import os
        # Try Groq first
        groq_key = os.getenv("GROQ_API_KEY")
        if self.api_key and (self.api_key.startswith("gsk_") or not groq_key):
            if self.api_key.startswith("gsk_"):
                groq_key = self.api_key
            elif not groq_key and not self.api_key.startswith("AIza") and not self.api_key.startswith("sk-ant"):
                groq_key = self.api_key
        if groq_key:
            try:
                try:
                    from langchain_groq import ChatGroq
                except ImportError:
                    from langchain_community.chat_models import ChatGroq
                model_name = self.preferred_model if self.preferred_model and ("llama" in self.preferred_model.lower() or "gemma" in self.preferred_model.lower() or "mixtral" in self.preferred_model.lower()) else "llama-3.3-70b-versatile"
                # Self-healing automatic upgrade for deprecated Groq models
                if "llama-3.1" in model_name:
                    model_name = "llama-3.3-70b-versatile"
                self._llms.append(ChatGroq(model_name=model_name, temperature=self.temperature, groq_api_key=groq_key, timeout=10.0, request_timeout=10.0, max_retries=1))
            except Exception as e:
                print(f"[LLM Init] ChatGroq fail: {e}")

        # Try Gemini second
        gemini_key = os.getenv("GEMINI_API_KEY")
        if self.api_key and self.api_key.startswith("AIza"):
            gemini_key = self.api_key
        if gemini_key:
            try:
                from langchain_google_genai import ChatGoogleGenerativeAI
                self._llms.append(ChatGoogleGenerativeAI(model="gemini-flash-latest", temperature=self.temperature, google_api_key=gemini_key, timeout=10.0, max_retries=1))
            except Exception as e:
                print(f"[LLM Init] Gemini fail: {e}")

        # Try Anthropic third
        ant_key = os.getenv("ANTHROPIC_API_KEY")
        if self.api_key and self.api_key.startswith("sk-ant"):
            ant_key = self.api_key
        if ant_key:
            try:
                from langchain_anthropic import ChatAnthropic
                self._llms.append(ChatAnthropic(model="claude-3-5-sonnet-20241022", temperature=self.temperature, anthropic_api_key=ant_key, max_tokens=self.max_tokens, timeout=10.0, max_retries=1))
            except Exception as e:
                print(f"[LLM Init] Anthropic fail: {e}")

        # Final catch-all if still empty
        if not self._llms and self.api_key:
            try:
                try:
                    from langchain_groq import ChatGroq
                except ImportError:
                    from langchain_community.chat_models import ChatGroq
                self._llms.append(ChatGroq(model_name="llama-3.3-70b-versatile", temperature=self.temperature, groq_api_key=self.api_key, timeout=10.0, request_timeout=10.0, max_retries=1))
            except Exception:
                try:
                    from langchain_google_genai import ChatGoogleGenerativeAI
                    self._llms.append(ChatGoogleGenerativeAI(model="gemini-flash-latest", temperature=self.temperature, google_api_key=self.api_key, timeout=10.0, max_retries=1))
                except Exception:
                    pass

    def invoke(self, input, *args, **kwargs):
        last_error = None
        for idx, llm in enumerate(self._llms):
            try:
                return llm.invoke(input, *args, **kwargs)
            except Exception as e:
                print(f"[ResilientLLM] Invoke failed on model {idx+1}/{len(self._llms)}: {e}. Cascading...")
                last_error = e
        if last_error:
            raise last_error
        raise ValueError("No active or valid LLM providers available to execute invoke.")

    def stream(self, input, *args, **kwargs):
        last_error = None
        for idx, llm in enumerate(self._llms):
            try:
                yield from llm.stream(input, *args, **kwargs)
                return
            except Exception as e:
                print(f"[ResilientLLM] Stream failed on model {idx+1}/{len(self._llms)}: {e}. Cascading...")
                last_error = e
        if last_error:
            raise last_error
        raise ValueError("No active or valid LLM providers available to execute stream.")

    def __getattr__(self, name):
        if name == "_llms":
            raise AttributeError(name)
        if hasattr(self, "_llms") and self._llms:
            return getattr(self._llms[0], name)
        raise AttributeError(f"'ResilientFallbackLLM' has no attribute '{name}'")


def get_groq_or_fallback_llm(api_key=None, temperature=0.7, max_tokens=2048, preferred_model=None):
    """
    Returns a resilient fallback LLM proxy wrapper that handles dynamic failovers.
    """
    return ResilientFallbackLLM(api_key=api_key, temperature=temperature, max_tokens=max_tokens, preferred_model=preferred_model)


