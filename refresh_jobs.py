"""Clean old seeded jobs with no links and re-scrape fresh ones."""
from utils.helpers import load_env
load_env()
from database.db import get_connection, insert_jobs
from scrapers.job_scraper import fetch_jobs

conn = get_connection()
try:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM jobs WHERE link IS NULL OR link = ''")
        deleted = cur.rowcount
        print(f"Deleted {deleted} old jobs without links")
    conn.commit()
finally:
    conn.close()

# Now fetch fresh real jobs
print("\nFetching fresh jobs from all sources...")
jobs = fetch_jobs("Data Scientist", max_per_source=15)
saved = insert_jobs(jobs)
print(f"Saved {saved} new real jobs to database")

jobs2 = fetch_jobs("Software Engineer", max_per_source=15)
saved2 = insert_jobs(jobs2)
print(f"Saved {saved2} more real jobs to database")
