from database.db import Session, Job

session = Session()
jobs = session.query(Job).all()
deleted = len(jobs)
for job in jobs:
    session.delete(job)
session.commit()
print(f"Deleted {deleted} old mock jobs to ensure fresh specific-URLs apply")
