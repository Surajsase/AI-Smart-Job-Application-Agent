from database.db import Session
from database.models import Job
s = Session()
jobs = s.query(Job).filter(Job.apply_url != None).filter(Job.apply_url != '').limit(20).all()
for j in jobs:
    url = (j.apply_url or j.link or "")
    title = (j.title or "")[:40]
    source = (j.source or "")
    print(f"[{source}] {title:40s} -> {url[:100]}")
s.close()
