from database.db import Session, Job

session = Session()
jobs = session.query(Job).all()
indian_sources = ['naukri', 'linkedin jobs', 'internshala', 'cutshort', 'instahyre', 'foundit', 'timesjobs', 'naukri.com', 'linkedin']

deleted = 0
for job in jobs:
    source = job.source.lower() if job.source else ""
    if source not in indian_sources:
        session.delete(job)
        deleted += 1

session.commit()
print(f"Deleted {deleted} global jobs")
