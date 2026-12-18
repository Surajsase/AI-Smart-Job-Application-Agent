"""
Patch: Fix all stored job URLs to be as specific as possible.
For mock Naukri jobs: use company-specific search  → naukri.com/tech-mahindra-jobs?k=Machine+Learning+Engineer
For mock TimesJobs:  use title+location search
Run once: python patch_bad_urls.py
"""
import re
import urllib.parse
from database.db import Session
from database.models import Job

session = Session()
try:
    jobs = session.query(Job).all()
    patched = 0
    for job in jobs:
        url    = (job.apply_url or job.link or "").strip()
        source = (job.source or "").lower()
        title  = (job.title   or "").strip()
        comp   = (job.company or "").strip()
        city   = (job.city or job.location or "india").split(",")[0].strip()

        # Detect fake / non-specific URLs:
        # 1. Ends with a 6–7 digit random number (old pattern)
        # 2. Is just a generic title-slug search without company (previous patch)
        is_generic_naukri = (
            "naukri.com" in url
            and "-jobs-in-" in url
            and not any(c.lower().replace(" ", "-") in url for c in [comp] if comp)
        )
        is_fake_random = bool(re.search(r'-\d{6,7}$', url))

        if not (is_fake_random or is_generic_naukri):
            continue  # already has a good URL

        title_q    = urllib.parse.quote(title)
        loc_q      = urllib.parse.quote(city)
        comp_slug  = re.sub(r"[^a-z0-9]+", "-", comp.lower()).strip("-")
        title_slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")

        if "naukri" in source:
            # Most targeted: company jobs page filtered by job title keyword
            if comp_slug:
                new_url = f"https://www.naukri.com/{comp_slug}-jobs?k={title_q}"
            else:
                new_url = f"https://www.naukri.com/{title_slug}-jobs?k={title_q}"

        elif "timesjobs" in source:
            new_url = (
                f"https://www.timesjobs.com/candidate/job-search.html"
                f"?searchType=personalizedSearch&from=submit"
                f"&txtKeywords={title_q}&txtLocation={loc_q}"
            )
        elif "linkedin" in source:
            new_url = (
                f"https://www.linkedin.com/jobs/search/"
                f"?keywords={title_q}&location={loc_q}"
            )
        elif "cutshort" in source:
            new_url = f"https://cutshort.io/jobs?q={title_q}"
        elif "instahyre" in source:
            new_url = f"https://www.instahyre.com/search-jobs/?q={title_q}&loc={loc_q}"
        elif "foundit" in source:
            new_url = f"https://www.foundit.in/srp/results?query={title_q}&location={loc_q}"
        else:
            continue

        job.apply_url = new_url
        job.link      = new_url
        patched += 1
        print(f"[FIXED] [{source}] {title[:45]:45s} | {comp[:25]:25s} -> {new_url[:90]}")

    session.commit()
    print(f"\nDone. Patched {patched} URLs.")
finally:
    session.close()
