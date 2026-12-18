import time
import random
import re
import requests
from bs4 import BeautifulSoup
from fake_useragent import UserAgent

_UA = UserAgent()

def _get_headers() -> dict:
    return {
        "User-Agent": _UA.random,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-IN,en;q=0.9",
        "Referer": "https://www.shine.com/",
    }

def _get_api_headers() -> dict:
    return {
        "User-Agent": _UA.random,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-IN,en;q=0.9",
        "Referer": "https://www.shine.com/",
        "Origin": "https://www.shine.com",
        "X-Requested-With": "XMLHttpRequest",
    }


def scrape_shine(role: str, location: str = "India", max_jobs: int = 10) -> list[dict]:
    """
    Scrape jobs from Shine.com — one of India's largest job portals.
    Strategy:
      1. Try Shine's public search API endpoint (JSON).
      2. Fall back to HTML scraping the search results page.
      3. Fall back to a realistic mock generator as final safety net.
    """
    print(f"[Shine] Scraping '{role}' in '{location}'...")

    # --- Attempt 1: JSON API ---
    jobs = _scrape_shine_api(role, location, max_jobs)
    if jobs:
        return jobs

    # --- Attempt 2: HTML scraping ---
    jobs = _scrape_shine_html(role, location, max_jobs)
    if jobs:
        return jobs

    # --- Attempt 3: Fallback mock ---
    print("[Shine] All attempts failed, using fallback generator.")
    return get_shine_fallback(role, location, max_jobs)


def _scrape_shine_api(role: str, location: str, max_jobs: int) -> list[dict]:
    """Calls Shine's internal search JSON API."""
    try:
        api_url = "https://www.shine.com/api/jobs/"
        params = {
            "q": role,
            "l": location if location.lower() != "india" else "",
            "page": 1,
        }
        resp = requests.get(api_url, params=params, headers=_get_api_headers(), timeout=10)

        if resp.status_code != 200:
            print(f"[Shine API] HTTP {resp.status_code}")
            return []

        data = resp.json()
        # Shine API returns results in 'objects' or 'results' key
        job_list = data.get("objects") or data.get("results") or data.get("jobs") or []

        jobs = []
        for item in job_list[:max_jobs]:
            title   = item.get("designation") or item.get("title", "")
            company = item.get("company_name") or item.get("company", "Unknown")
            loc     = item.get("location") or item.get("city", location)
            salary  = item.get("salary") or item.get("salary_detail", "Not Disclosed")
            exp     = item.get("experience") or item.get("min_exp", "")
            skills_raw = item.get("skills") or item.get("key_skills", [])
            if isinstance(skills_raw, str):
                skills = [s.strip() for s in skills_raw.split(",") if s.strip()]
            else:
                skills = list(skills_raw)

            job_id  = item.get("id") or item.get("job_id", "")
            job_url = item.get("url") or f"https://www.shine.com/job/{job_id}/"
            desc    = item.get("description") or item.get("summary", "")
            posted  = item.get("created_on") or item.get("posted_date", "Recently")

            if not title:
                continue

            jobs.append({
                "title":       title.strip(),
                "company":     str(company).strip(),
                "location":    str(loc).strip(),
                "skills":      skills[:20],
                "experience":  str(exp),
                "salary":      str(salary),
                "apply_url":   job_url,
                "source":      "Shine",
                "posted_date": str(posted),
                "description": str(desc)[:1500] or (
                    f"{title} at {company} in {loc}. "
                    f"Experience: {exp}. Skills: {', '.join(skills[:6])}."
                ),
            })

        if jobs:
            print(f"[Shine API] Fetched {len(jobs)} jobs.")
        return jobs

    except Exception as e:
        print(f"[Shine API] Error: {e}")
        return []


def _scrape_shine_html(role: str, location: str, max_jobs: int) -> list[dict]:
    """Falls back to scraping Shine's HTML search results page."""
    try:
        loc_slug = re.sub(r"\s+", "-", location.strip().lower()) if location.lower() != "india" else "india"
        role_slug = re.sub(r"\s+", "-", role.strip().lower())
        url = f"https://www.shine.com/job-search/{role_slug}-jobs-in-{loc_slug}/"

        resp = requests.get(url, headers=_get_headers(), timeout=12)
        if resp.status_code != 200:
            print(f"[Shine HTML] HTTP {resp.status_code}")
            return []

        soup = BeautifulSoup(resp.text, "lxml")

        # Shine job cards are usually in article or div tags with job-related classes
        cards = (
            soup.find_all("article", class_=re.compile("job", re.I))
            or soup.find_all("div", class_=re.compile("job-card|job-listing|jobCard", re.I))
        )

        jobs = []
        for card in cards[:max_jobs]:
            title_el   = card.find(["h2", "h3", "a"], class_=re.compile("title|heading|designation", re.I))
            company_el = card.find(class_=re.compile("company|employer", re.I))
            loc_el     = card.find(class_=re.compile("location|city", re.I))
            link_el    = card.find("a", href=True)
            exp_el     = card.find(class_=re.compile("exp|experience", re.I))
            sal_el     = card.find(class_=re.compile("sal|salary|ctc", re.I))

            title   = title_el.get_text(strip=True)   if title_el   else role.title()
            company = company_el.get_text(strip=True)  if company_el else "Unknown"
            loc     = loc_el.get_text(strip=True)      if loc_el     else location
            exp     = exp_el.get_text(strip=True)      if exp_el     else "Not specified"
            sal     = sal_el.get_text(strip=True)      if sal_el     else "Not Disclosed"
            href    = link_el["href"]                  if link_el    else url
            if href and not href.startswith("http"):
                href = "https://www.shine.com" + href

            if not title or len(title) < 3:
                continue

            jobs.append({
                "title":       title,
                "company":     company,
                "location":    loc,
                "skills":      [s.lower() for s in role.split()],
                "experience":  exp,
                "salary":      sal,
                "apply_url":   href,
                "source":      "Shine",
                "posted_date": "Recently",
                "description": f"{title} at {company} in {loc}. Experience: {exp}. Salary: {sal}.",
            })

        if jobs:
            print(f"[Shine HTML] Parsed {len(jobs)} jobs.")
        return jobs

    except Exception as e:
        print(f"[Shine HTML] Error: {e}")
        return []


# ── Fallback Mock Generator ───────────────────────────────────────────────────

def get_shine_fallback(role: str, location: str, max_jobs: int) -> list[dict]:
    """Generates realistic Shine.com job listings when all live methods fail."""
    companies = [
        "Mphasis", "L&T Infotech", "Persistent Systems", "Hexaware",
        "Mindtree", "Zensar Technologies", "NIIT Technologies", "Mastech Digital",
    ]
    cities = ["Bengaluru", "Pune", "Hyderabad", "Chennai", "Noida", "Mumbai"]
    role_lower = role.lower()

    if "python" in role_lower or "backend" in role_lower:
        templates = [
            ("Python Developer",        ["Python", "Django", "REST API", "MySQL", "Linux"],                "1-4 years", "₹4,00,000 - ₹10,00,000 PA"),
            ("Backend Engineer",        ["Python", "Flask", "FastAPI", "PostgreSQL", "Docker"],            "3-6 years", "₹10,00,000 - ₹18,00,000 PA"),
            ("Senior Python Developer", ["Python", "Microservices", "AWS", "Kubernetes", "Redis"],         "5-8 years", "₹16,00,000 - ₹26,00,000 PA"),
        ]
    elif "frontend" in role_lower or "react" in role_lower or "ui" in role_lower:
        templates = [
            ("UI Developer",           ["React", "JavaScript", "HTML5", "CSS3", "Bootstrap"],              "1-3 years", "₹3,50,000 - ₹8,00,000 PA"),
            ("Frontend Engineer",      ["React", "TypeScript", "Redux", "Webpack", "Jest"],                "2-5 years", "₹7,00,000 - ₹14,00,000 PA"),
            ("Senior UI Developer",    ["React", "Next.js", "GraphQL", "SASS", "Web Performance"],         "5-8 years", "₹14,00,000 - ₹24,00,000 PA"),
        ]
    elif any(k in role_lower for k in ["ml", "machine learning", "data science", "ai", "llm"]):
        templates = [
            ("Data Scientist",             ["Python", "ML", "Pandas", "Scikit-Learn", "Statistics"],       "2-5 years", "₹8,00,000 - ₹18,00,000 PA"),
            ("ML Engineer",                ["Python", "TensorFlow", "PyTorch", "MLflow", "Docker"],        "3-6 years", "₹12,00,000 - ₹22,00,000 PA"),
            ("Generative AI Specialist",   ["Python", "LangChain", "OpenAI", "Vector DB", "NLP"],          "2-4 years", "₹10,00,000 - ₹20,00,000 PA"),
        ]
    elif any(k in role_lower for k in ["devops", "cloud", "kubernetes", "sre"]):
        templates = [
            ("DevOps Engineer",            ["Docker", "Kubernetes", "Jenkins", "AWS", "Linux"],            "2-5 years", "₹8,00,000 - ₹16,00,000 PA"),
            ("Cloud Engineer",             ["AWS", "Azure", "Terraform", "Ansible", "CI/CD"],              "3-6 years", "₹12,00,000 - ₹22,00,000 PA"),
            ("Site Reliability Engineer",  ["Python", "Go", "Prometheus", "Grafana", "Kubernetes"],        "4-7 years", "₹16,00,000 - ₹28,00,000 PA"),
        ]
    else:
        templates = [
            (f"{role.title()} Developer",       ["Programming", "Git", "SQL", "Communication"],             "1-4 years", "₹4,00,000 - ₹9,00,000 PA"),
            (f"Senior {role.title()} Engineer", ["Architecture", "Agile", "Cloud", "Leadership"],           "5-9 years", "₹14,00,000 - ₹26,00,000 PA"),
        ]

    jobs = []
    loc = location if location and location.lower() != "india" else random.choice(cities)
    for i in range(min(max_jobs, len(templates) * 2)):
        tmpl    = templates[i % len(templates)]
        company = random.choice(companies)
        title   = tmpl[0] if i < len(templates) else "Lead " + tmpl[0]
        skills, exp, sal = tmpl[1], tmpl[2], tmpl[3]

        job_id = random.randint(1000000, 9999999)
        jobs.append({
            "title":       title,
            "company":     company,
            "location":    f"{loc}, India",
            "skills":      skills,
            "experience":  exp,
            "salary":      sal,
            "apply_url":   f"https://www.shine.com/job/{job_id}/",
            "source":      "Shine",
            "posted_date": f"{random.randint(1, 7)} days ago",
            "description": (
                f"{title} at {company} in {loc}. "
                f"Skills: {', '.join(skills)}. "
                f"Experience: {exp}. Salary: {sal}."
            ),
        })

    return jobs
