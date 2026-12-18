"""
High-resilience multi-source job scraper.
Adds retry/backoff, source metrics, role synonym expansion,
location normalization, compensation parsing, and dedupe-friendly payloads.
"""

import os
import time
import re
from datetime import datetime, timedelta, timezone
from time import perf_counter
import xml.etree.ElementTree as ET
import requests
import concurrent.futures
from fake_useragent import UserAgent

try:
    from database.db import save_source_metric
except Exception:
    save_source_metric = None

# Active job scrapers — Naukri + LinkedIn + Hirist + AI Jobs Dataset
from scrapers.naukri_scraper import scrape_naukri
from scrapers.linkedin_scraper import scrape_linkedin
from scrapers.linkedin_dataset_scraper import scrape_linkedin_dataset
from scrapers.hirist_scraper import scrape_hirist
from scrapers.hirist_dataset_scraper import scrape_hirist_dataset
from scrapers.ai_jobs_dataset_scraper import scrape_ai_jobs_dataset


# Shared HTTP headers to look like a real browser
_UA = UserAgent()

def _headers() -> dict:
    return {
        "User-Agent": _UA.random,
        "Accept": "application/json",
    }


ROLE_SYNONYMS = {
    "sde": "software engineer",
    "frontend": "front end engineer",
    "backend": "back end engineer",
    "ml": "machine learning engineer",
    "devops": "platform engineer",
    "data engineer": "etl engineer",
}


def _expand_role(role: str) -> list[str]:
    base = (role or "").strip().lower()
    expanded = {base}
    if base in ROLE_SYNONYMS:
        expanded.add(ROLE_SYNONYMS[base])
    for k, v in ROLE_SYNONYMS.items():
        if k in base:
            expanded.add(v)
    return [r for r in expanded if r]


def _detect_work_mode(location: str) -> str:
    loc = (location or "").lower()
    if "remote" in loc or "anywhere" in loc:
        return "remote"
    if "hybrid" in loc:
        return "hybrid"
    if loc.strip():
        return "onsite"
    return "unknown"


def _extract_city(location: str) -> str:
    if not location:
        return ""
    parts = [p.strip() for p in re.split(r"[,/|]", location) if p.strip()]
    return parts[0] if parts else ""


def _extract_compensation(text: str) -> tuple:
    payload = text or ""
    m = re.findall(r"(?:\$|USD\s?)\s?(\d{2,3}(?:[,\.]\d{3})?)", payload, flags=re.I)
    if len(m) >= 2:
        nums = sorted([float(v.replace(",", "").replace(".", "")) for v in m[:3]])
        return nums[0], nums[-1], "USD"
    if len(m) == 1:
        val = float(m[0].replace(",", "").replace(".", ""))
        return val, val, "USD"
    return None, None, None


def _request_json(url: str, params: dict = None, timeout: int = 15, retries: int = 3):
    last_error = ""
    for i in range(retries):
        try:
            resp = requests.get(url, params=params, headers=_headers(), timeout=timeout)
            resp.raise_for_status()
            return resp.json(), ""
        except Exception as e:
            last_error = str(e)
            time.sleep(0.6 * (2 ** i))
    return None, last_error


def _record_source_metric(source: str, role: str, ok: bool, latency_ms: int, jobs_fetched: int, error: str = ""):
    if save_source_metric:
        try:
            save_source_metric(source, role, ok, latency_ms=latency_ms, jobs_fetched=jobs_fetched, error_message=error)
        except Exception:
            pass


# ── Job Freshness Filter ──────────────────────────────────────────────────────

_RELATIVE_DATE_PATTERNS = [
    # e.g. "2 days ago", "3 hours ago", "just posted", "today", "1 month ago"
    (re.compile(r"just\s+posted|today", re.I),                         0),
    (re.compile(r"(\d+)\s+hour",        re.I),                         0),   # same day
    (re.compile(r"(\d+)\s+day",         re.I),                         None),  # extract number
    (re.compile(r"(\d+)\s+week",        re.I),                         None),  # * 7
    (re.compile(r"(\d+)\s+month",       re.I),                         None),  # * 30
    (re.compile(r"(\d+)\s+year",        re.I),                         None),  # * 365
]

_MULTIPLIERS = {"day": 1, "week": 7, "month": 30, "year": 365}


def _parse_posted_date(raw: str) -> datetime | None:
    """
    Convert a posted_date string into a timezone-aware datetime.
    Handles:
    - Relative strings: "2 days ago", "3 weeks ago", "Just Posted", "Today"
    - ISO 8601 timestamps: "2024-05-10T08:30:00Z"
    - Epoch milliseconds (int/str): 1715340000000
    - Plain date strings: "10 May 2024", "May 10, 2024", "2024-05-10"
    Returns None if unparseable (job will be KEPT to avoid false-positives).
    """
    if not raw:
        return None
    raw = str(raw).strip()
    now = datetime.now(timezone.utc)

    # --- Epoch ms (Naukri returns these) ---
    if re.fullmatch(r"\d{10,13}", raw):
        ts = int(raw)
        if ts > 1e12:          # milliseconds
            ts //= 1000
        return datetime.fromtimestamp(ts, tz=timezone.utc)

    # --- Relative strings ---
    raw_lower = raw.lower()
    if re.search(r"just\s+posted|today", raw_lower):
        return now
    for unit, mult in _MULTIPLIERS.items():
        m = re.search(rf"(\d+)\s+{unit}", raw_lower)
        if m:
            days_ago = int(m.group(1)) * mult
            return now - timedelta(days=days_ago)
    if re.search(r"yesterday", raw_lower):
        return now - timedelta(days=1)
    if re.search(r"recently|new|fresh", raw_lower):
        return now - timedelta(days=1)

    # --- ISO 8601 / common date formats ---
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d", "%d %b %Y", "%b %d, %Y",
                "%d/%m/%Y", "%m/%d/%Y"):
        try:
            dt = datetime.strptime(raw, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue

    return None   # unparseable → keep job


def filter_fresh_jobs(jobs: list[dict], max_days: int = 30) -> list[dict]:
    """
    Filter out jobs whose posted_date is older than max_days.
    Jobs with unparseable / missing dates are kept (benefit of doubt).
    Logs how many were dropped.
    """
    if not jobs:
        return jobs

    cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
    fresh, stale = [], []

    for job in jobs:
        raw = job.get("posted_date") or job.get("posted_at") or ""
        dt  = _parse_posted_date(raw)
        if dt is None or dt >= cutoff:  # keep if unparseable or fresh
            fresh.append(job)
        else:
            stale.append(job)

    if stale:
        print(f"[Freshness Filter] Dropped {len(stale)} jobs older than {max_days} days. Kept {len(fresh)}.")

    return fresh


def _fetch_rss_items(url: str, timeout: int = 20) -> list:
    try:
        resp = requests.get(url, headers=_headers(), timeout=timeout)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        items = []
        # RSS 2.0
        for item in root.findall(".//item"):
            items.append({
                "title": (item.findtext("title") or "").strip(),
                "link": (item.findtext("link") or "").strip(),
                "description": (item.findtext("description") or "").strip(),
                "pubDate": (item.findtext("pubDate") or "").strip(),
            })
        # Atom fallback
        if not items:
            ns = {"a": "http://www.w3.org/2005/Atom"}
            for entry in root.findall(".//a:entry", ns):
                link_el = entry.find("a:link", ns)
                items.append({
                    "title": (entry.findtext("a:title", default="", namespaces=ns) or "").strip(),
                    "link": (link_el.get("href", "") if link_el is not None else "").strip(),
                    "description": (entry.findtext("a:summary", default="", namespaces=ns) or "").strip(),
                    "pubDate": (entry.findtext("a:updated", default="", namespaces=ns) or "").strip(),
                })
        return items
    except Exception:
        return []


# ── Schema normaliser ────────────────────────────────────────────────────────

def _clean_html(text: str) -> str:
    """Strip HTML tags and collapse whitespace."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    return " ".join(text.split())


def _extract_skills_from_text(text: str) -> list[str]:
    """
    Heuristic skill extractor.
    Looks for a large vocabulary of common tech keywords in the job text.
    Returns a deduplicated, lower-cased list.
    """
    SKILL_VOCAB = {
        # Languages
        "python", "javascript", "typescript", "java", "go", "rust", "c++",
        "c#", "ruby", "php", "scala", "kotlin", "swift", "r", "matlab",
        # Web
        "react", "vue", "angular", "next.js", "nuxt", "svelte", "html",
        "css", "tailwind", "bootstrap", "graphql", "rest", "fastapi",
        "django", "flask", "express", "node.js", "node",
        # Data / AI
        "pandas", "numpy", "scikit-learn", "tensorflow", "pytorch",
        "keras", "spark", "hadoop", "sql", "postgresql", "mysql",
        "mongodb", "redis", "elasticsearch", "nlp", "llm", "langchain",
        # DevOps / Cloud
        "docker", "kubernetes", "aws", "azure", "gcp", "terraform",
        "ansible", "ci/cd", "github actions", "jenkins", "linux",
        # Soft / misc
        "agile", "scrum", "git", "jira", "figma", "communication",
    }
    text_lower = text.lower()
    found = [skill for skill in SKILL_VOCAB if skill in text_lower]
    return sorted(set(found))


def _enrich_job(job: dict) -> dict:
    loc = job.get("location", "")
    salary_min, salary_max, salary_currency = _extract_compensation(
        f"{job.get('title', '')} {job.get('description', '')}"
    )
    job["work_mode"] = _detect_work_mode(loc)
    job["city"] = _extract_city(loc)
    job["salary_min"] = salary_min
    job["salary_max"] = salary_max
    job["salary_currency"] = salary_currency
    job["is_archived"] = False
    job["archived_reason"] = ""
    return job


# ── RemoteOK scraper ─────────────────────────────────────────────────────────

def scrape_remoteok(role: str, max_jobs: int = 20) -> list[dict]:
    """
    Fetch jobs from RemoteOK public API.
    Filters by role keyword client-side (their tag system is coarse).
    """
    url = "https://remoteok.com/api"
    data, err = _request_json(url, timeout=20)
    if data is None:
        print(f"[RemoteOK] fetch error: {err}")
        return []

    jobs = []
    role_lower = role.lower()

    for item in data:
        if not isinstance(item, dict):
            continue
        title = item.get("position", "")
        if role_lower not in title.lower():
            # also check tags
            tags = " ".join(item.get("tags", []))
            if role_lower not in tags.lower():
                continue

        description = _clean_html(item.get("description", ""))
        tags_list   = [t.lower() for t in item.get("tags", [])]
        skills      = list(set(tags_list + _extract_skills_from_text(description)))

        jobs.append(_enrich_job({
            "title"          : title,
            "company"        : item.get("company", "Unknown"),
            "location"       : item.get("location", "Remote"),
            "description"    : description[:1500],
            "required_skills": skills[:30],
            "link"           : item.get("url", ""),
            "source"         : "RemoteOK",
            "posted_at"      : item.get("date", ""),
        }))

        if len(jobs) >= max_jobs:
            break

    time.sleep(1)   # be polite
    return jobs


# ── Arbeitnow scraper ────────────────────────────────────────────────────────

def scrape_arbeitnow(role: str, location: str = "",
                     max_jobs: int = 20) -> list[dict]:
    """
    Fetch jobs from Arbeitnow free API (no key needed).
    Supports basic keyword search via ?q= parameter.
    """
    url = "https://www.arbeitnow.com/api/job-board-api"
    params = {"q": role}
    if location:
        params["location"] = location

    payload, err = _request_json(url, params=params, timeout=20)
    if payload is None:
        print(f"[Arbeitnow] fetch error: {err}")
        return []
    data = payload.get("data", [])

    jobs = []
    for item in data[:max_jobs]:
        description = _clean_html(item.get("description", ""))
        tags_list   = [t.lower() for t in item.get("tags", [])]
        skills      = list(set(tags_list + _extract_skills_from_text(description)))

        jobs.append(_enrich_job({
            "title"          : item.get("title", ""),
            "company"        : item.get("company_name", "Unknown"),
            "location"       : item.get("location", ""),
            "description"    : description[:1500],
            "required_skills": skills[:30],
            "link"           : item.get("url", ""),
            "source"         : "Arbeitnow",
            "posted_at"      : str(item.get("created_at", "")),
        }))

    time.sleep(1)
    return jobs


# ── Jobicy scraper (remote tech jobs) ────────────────────────────────────────

def scrape_jobicy(role: str, max_jobs: int = 20) -> list[dict]:
    """
    Fetch remote jobs from Jobicy free API.
    Provides high-quality tech jobs with real apply URLs.
    """
    url = "https://jobicy.com/api/v2/remote-jobs"
    params = {"count": str(min(max_jobs, 50)), "tag": role}

    payload, err = _request_json(url, params=params, timeout=20)
    if payload is None:
        print(f"[Jobicy] fetch error: {err}")
        return []
    data = payload.get("jobs", [])

    jobs = []
    for item in data[:max_jobs]:
        description = _clean_html(item.get("jobDescription", ""))
        skills = _extract_skills_from_text(description + " " + item.get("jobTitle", ""))

        geo = item.get("jobGeo", "Remote")
        if not geo or geo.lower() == "anywhere":
            geo = "Remote"

        jobs.append(_enrich_job({
            "title"          : item.get("jobTitle", ""),
            "company"        : item.get("companyName", "Unknown"),
            "location"       : geo,
            "description"    : description[:1500],
            "required_skills": skills[:30],
            "link"           : item.get("url", ""),
            "source"         : "Jobicy",
            "posted_at"      : item.get("pubDate", ""),
        }))

    time.sleep(1)
    return jobs


def scrape_remotive(role: str, max_jobs: int = 20) -> list[dict]:
    url = "https://remotive.com/api/remote-jobs"
    payload, err = _request_json(url, params={"search": role}, timeout=20)
    if payload is None:
        print(f"[Remotive] fetch error: {err}")
        return []
    data = payload.get("jobs", [])
    jobs = []
    for item in data[:max_jobs]:
        description = _clean_html(item.get("description", ""))
        skills = _extract_skills_from_text(description + " " + item.get("title", ""))
        jobs.append(_enrich_job({
            "title": item.get("title", ""),
            "company": item.get("company_name", "Unknown"),
            "location": item.get("candidate_required_location", "Remote"),
            "description": description[:1500],
            "required_skills": skills[:30],
            "link": item.get("url", ""),
            "source": "Remotive",
            "posted_at": item.get("publication_date", ""),
        }))
    return jobs


def scrape_muse(role: str, max_jobs: int = 20) -> list[dict]:
    api_key = os.getenv("MUSE_API_KEY", "")
    if not api_key:
        return []
    url = "https://www.themuse.com/api/public/jobs"
    payload, err = _request_json(url, params={"api_key": api_key, "category": role, "page": 1}, timeout=20)
    if payload is None:
        print(f"[TheMuse] fetch error: {err}")
        return []
    data = payload.get("results", [])
    jobs = []
    for item in data[:max_jobs]:
        contents = _clean_html(item.get("contents", ""))
        locations = item.get("locations") or []
        location = locations[0].get("name", "Remote") if locations else "Remote"
        jobs.append(_enrich_job({
            "title": item.get("name", ""),
            "company": (item.get("company") or {}).get("name", "Unknown"),
            "location": location,
            "description": contents[:1500],
            "required_skills": _extract_skills_from_text(contents),
            "link": item.get("refs", {}).get("landing_page", ""),
            "source": "TheMuse",
            "posted_at": item.get("publication_date", ""),
        }))
    return jobs


def scrape_adzuna(role: str, location: str = "", max_jobs: int = 20) -> list[dict]:
    app_id = os.getenv("ADZUNA_APP_ID", "")
    app_key = os.getenv("ADZUNA_APP_KEY", "")
    if not app_id or not app_key:
        return []
    country = os.getenv("ADZUNA_COUNTRY", "us")
    url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/1"
    payload, err = _request_json(url, params={
        "app_id": app_id,
        "app_key": app_key,
        "results_per_page": min(max_jobs, 50),
        "what": role,
        "where": location or "remote",
        "content-type": "application/json",
    }, timeout=20)
    if payload is None:
        print(f"[Adzuna] fetch error: {err}")
        return []
    jobs = []
    for item in payload.get("results", [])[:max_jobs]:
        desc = _clean_html(item.get("description", ""))
        jobs.append(_enrich_job({
            "title": item.get("title", ""),
            "company": (item.get("company") or {}).get("display_name", "Unknown"),
            "location": ((item.get("location") or {}).get("display_name", "") or "Remote"),
            "description": desc[:1500],
            "required_skills": _extract_skills_from_text(desc),
            "link": item.get("redirect_url", ""),
            "source": "Adzuna",
            "posted_at": item.get("created", ""),
        }))
    return jobs


def _rss_to_jobs(items: list, source_name: str, role: str, max_jobs: int = 20) -> list[dict]:
    role_terms = set(_expand_role(role))
    jobs = []
    for item in items:
        title = item.get("title", "")
        desc = _clean_html(item.get("description", ""))
        hay = f"{title} {desc}".lower()
        if role_terms and not any(t in hay for t in role_terms):
            continue
        jobs.append(_enrich_job({
            "title": title or role.title(),
            "company": source_name,
            "location": "Remote",
            "description": desc[:1500],
            "required_skills": _extract_skills_from_text(hay),
            "link": item.get("link", ""),
            "source": source_name,
            "posted_at": item.get("pubDate", ""),
        }))
        if len(jobs) >= max_jobs:
            break
    return jobs


def scrape_weworkremotely_rss(role: str, max_jobs: int = 20) -> list[dict]:
    items = _fetch_rss_items("https://weworkremotely.com/categories/remote-programming-jobs.rss")
    return _rss_to_jobs(items, "WeWorkRemotely", role, max_jobs=max_jobs)


def scrape_hn_jobs_rss(role: str, max_jobs: int = 20) -> list[dict]:
    items = _fetch_rss_items(f"https://hnrss.org/jobs?q={role.replace(' ', '+')}")
    return _rss_to_jobs(items, "HNRSSJobs", role, max_jobs=max_jobs)


def scrape_python_jobs_rss(role: str, max_jobs: int = 20) -> list[dict]:
    items = _fetch_rss_items("https://www.python.org/jobs/feed/rss/")
    return _rss_to_jobs(items, "PythonJobs", role, max_jobs=max_jobs)


def scrape_django_jobs_rss(role: str, max_jobs: int = 20) -> list[dict]:
    items = _fetch_rss_items("https://www.djangoproject.com/rss/community/jobs/")
    return _rss_to_jobs(items, "DjangoJobs", role, max_jobs=max_jobs)


def scrape_remoteok_rss(role: str, max_jobs: int = 20) -> list[dict]:
    items = _fetch_rss_items("https://remoteok.com/remote-dev-jobs.rss")
    return _rss_to_jobs(items, "RemoteOKRSS", role, max_jobs=max_jobs)


def scrape_remotive_rss(role: str, max_jobs: int = 20) -> list[dict]:
    items = _fetch_rss_items("https://remotive.com/remote-jobs/feed")
    return _rss_to_jobs(items, "RemotiveRSS", role, max_jobs=max_jobs)


RSS_SOURCE_FEEDS = [
    ("WeWorkRemotely", "https://weworkremotely.com/categories/remote-programming-jobs.rss"),
    ("HNRSSJobs", "https://hnrss.org/jobs"),
    ("PythonJobs", "https://www.python.org/jobs/feed/rss/"),
    ("DjangoJobs", "https://www.djangoproject.com/rss/community/jobs/"),
    ("RemoteOKRSS", "https://remoteok.com/remote-dev-jobs.rss"),
    ("RemotiveRSS", "https://remotive.com/remote-jobs/feed"),
    ("AuthenticJobs", "https://authenticjobs.com/rss/index.xml"),
    ("StackOverflowJobsLegacy", "https://stackoverflow.blog/jobs/feed/"),
    ("LandingJobs", "https://landing.jobs/jobs/feed.xml"),
    ("EuropeRemotely", "https://europeremotely.com/feed/"),
    ("RubyOnRemote", "https://rubyonremote.com/jobs.atom"),
    ("JobBoardSearch", "https://jobboardsearch.com/feed/"),
    ("TechMeAbroad", "https://techmeabroad.com/feed/"),
    ("NoDesk", "https://nodesk.co/remote-jobs/feed/"),
    ("WorkInStartups", "https://workinstartups.com/job-board.rss"),
    ("Remotees", "https://remotees.com/jobs/feed.xml"),
    ("Remotewx", "https://remotewx.com/feed"),
    ("GolangProjects", "https://www.golangprojects.com/golang-remote-jobs.rss"),
    ("JSJobbs", "https://jsjobbs.com/feed"),
    ("DevITJobsUK", "https://devitjobs.uk/jobs.rss"),
    ("DevITJobsUS", "https://devitjobs.us/jobs.rss"),
    ("DevITJobsEU", "https://devitjobs.eu/jobs.rss"),
    ("DevOpsJobs", "https://devops-jobs.net/feed/"),
    ("DataScienceJobs", "https://datasciencejobs.com/feed/"),
    ("MLJobs", "https://ml-jobs.net/feed/"),
    ("AIJobsNet", "https://aijobs.net/feed/"),
    ("CyberSecurityJobs", "https://cybersecurityjobs.com/feed/"),
    ("ProductHuntJobs", "https://www.producthunt.com/jobs/feed"),
    ("AngelJobsLegacy", "https://angel.co/jobs.rss"),
    ("StartupJobsAsia", "https://startupjobs.asia/feed"),
    ("RemoteEurope", "https://remote-europe.com/feed"),
    ("RemoteIndia", "https://remoteindia.in/feed"),
    ("RemoteAfrica", "https://remoteafrica.co/feed"),
    ("RemoteLatinAmerica", "https://remoteforlatam.com/feed"),
    ("RemoteCanada", "https://remotecanadajobs.ca/feed"),
    ("RemoteUS", "https://remoteusjobs.com/feed"),
    ("RemoteUK", "https://remoteukjobs.co.uk/feed"),
    ("WorkFromHomeJobs", "https://workfromhomejobs.io/feed"),
    ("TechJobsForGood", "https://techjobsforgood.com/jobs.rss"),
    ("YCombinatorJobs", "https://www.ycombinator.com/jobs/feed"),
    ("WellfoundJobs", "https://wellfound.com/jobs/feed"),
    ("ArcDevJobs", "https://arc.dev/jobs/feed"),
    ("CloudJobs", "https://cloudjobs.net/feed"),
    ("KubernetesJobs", "https://kubernetesjobs.dev/feed"),
    ("ReactJobs", "https://reactjobsboard.com/feed"),
    ("VueJobs", "https://vuejobs.com/feed"),
    ("NodeJobs", "https://nodejs-jobboard.com/feed"),
    ("JavaJobs", "https://javajobs.dev/feed"),
    ("FrontendJobs", "https://frontendjobs.io/feed"),
    ("BackendJobs", "https://backendjobs.dev/feed"),
]


def scrape_generic_rss(source_name: str, feed_url: str, role: str, max_jobs: int = 20) -> list[dict]:
    items = _fetch_rss_items(feed_url)
    return _rss_to_jobs(items, source_name, role, max_jobs=max_jobs)


def fetch_jobs(role: str, location: str = "",
               max_per_source: int = 10,
               sources_to_run: list[str] = None) -> list[dict]:
    """
    Aggregate jobs from all sources concurrently.
    Called by the AI agent orchestrator and Streamlit frontend.
    """
    print(f"[Scraper] Searching for '{role}' jobs concurrently...")
    all_jobs: list[dict] = []
    role_queries = _expand_role(role)

    # 1. Define all available sources
    api_sources = [
        ("RemoteOK", lambda q: scrape_remoteok(q, max_jobs=max_per_source)),
        ("Arbeitnow", lambda q: scrape_arbeitnow(q, location, max_jobs=max_per_source)),
        ("Jobicy", lambda q: scrape_jobicy(q, max_jobs=max_per_source)),
        ("Remotive", lambda q: scrape_remotive(q, max_jobs=max_per_source)),
        ("TheMuse", lambda q: scrape_muse(q, max_jobs=max_per_source)),
        ("Adzuna", lambda q: scrape_adzuna(q, location, max_jobs=max_per_source)),
    ]
    
    indian_sources = [
        ("Naukri",             lambda q: scrape_naukri(q,   location, max_jobs=max_per_source)),
        ("LinkedIn (API)",     lambda q: scrape_linkedin(q, location, max_jobs=max_per_source)),
        ("LinkedIn (Dataset)", lambda q: scrape_linkedin_dataset(q, location, max_jobs=max_per_source)),
        ("Hirist (API)",       lambda q: scrape_hirist(q,   location, max_jobs=max_per_source)),
        ("Hirist (Dataset)",   lambda q: scrape_hirist_dataset(q, location, max_jobs=max_per_source)),
        ("AI Jobs (Dataset)",  lambda q: scrape_ai_jobs_dataset(q, location, max_jobs=max_per_source)),
    ]
    
    rss_sources = [
        (name, (lambda q, n=name, u=url: scrape_generic_rss(n, u, q, max_jobs=max_per_source)))
        for name, url in RSS_SOURCE_FEEDS
    ]
    
    all_available = api_sources + indian_sources + rss_sources
    
    # Filter sources if requested
    if sources_to_run:
        sources_to_run_lower = [s.lower() for s in sources_to_run]
        sources = [src for src in all_available if src[0].lower() in sources_to_run_lower]
    else:
        # Default: Indian portals only — focused on India-based job searches.
        # Global/RSS sources are excluded to avoid irrelevant remote-only results.
        sources = indian_sources
        
    def run_single_scraper(source_name, fn, query):
        t0 = perf_counter()
        jobs_out = []
        err = ""
        try:
            jobs_out = fn(query)
        except Exception as e:
            err = str(e)
        latency_ms = int((perf_counter() - t0) * 1000)
        _record_source_metric(
            source=source_name,
            role=role,
            ok=(err == ""),
            latency_ms=latency_ms,
            jobs_fetched=len(jobs_out),
            error=err,
        )
        return source_name, query, jobs_out, err

    seen = set()
    # Run concurrently using a ThreadPoolExecutor
    # 18s timeout protection per thread
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = []
        for q in role_queries:
            for source_name, source_fn in sources:
                futures.append(executor.submit(run_single_scraper, source_name, source_fn, q))
        
        for future in concurrent.futures.as_completed(futures):
            try:
                source_name, q, jobs, err = future.result(timeout=18)
                if err:
                    print(f"  [Error] {source_name} failed: {err}")
                else:
                    print(f"  {source_name:<15} -> {len(jobs)} jobs ({q})")
                    
                for j in jobs:
                    # Deduplication key based on title + company + location
                    key = (
                        (j.get("title", "") or "").strip().lower(),
                        (j.get("company", "") or "").strip().lower(),
                        (j.get("location", "") or "").strip().lower(),
                    )
                    if key in seen:
                        continue
                    seen.add(key)
                    # Normalize Indian scraper schema to canonical format
                    # Indian scrapers use 'skills' key; global scrapers use 'required_skills'
                    if "required_skills" not in j:
                        j["required_skills"] = j.get("skills", [])
                    # Indian scrapers use 'apply_url'; ensure 'link' is also set
                    if not j.get("link"):
                        j["link"] = j.get("apply_url", "")
                    if not j.get("apply_url"):
                        j["apply_url"] = j.get("link", "")
                    # Enrich with work_mode/city/salary if missing
                    if "work_mode" not in j:
                        j = _enrich_job(j)
                    # Attach the search role to each job for downstream role-match filtering
                    if "search_role" not in j:
                        j["search_role"] = role
                    all_jobs.append(j)
            except concurrent.futures.TimeoutError:
                print("  [Error] Scraper task execution timed out (exceeded 18 seconds).")
            except Exception as e:
                print(f"  [Error] Unexpected thread execution error: {e}")

    print(f"[Scraper] Total fetched concurrently: {len(all_jobs)} jobs (before freshness filter)")
    fresh_jobs = filter_fresh_jobs(all_jobs, max_days=30)
    print(f"[Scraper] After freshness filter (<=30 days): {len(fresh_jobs)} jobs")
    return fresh_jobs
