from database.db import Session, Job, Application

def clear_data():
    session = Session()
    try:
        # Delete all applications (AI matches)
        apps_deleted = session.query(Application).delete()
        # Delete all scraped jobs
        jobs_deleted = session.query(Job).delete()
        
        session.commit()
        print(f"✅ Cleared data successfully!")
        print(f"   Deleted Applications (Matches): {apps_deleted}")
        print(f"   Deleted Jobs: {jobs_deleted}")
    except Exception as e:
        session.rollback()
        print(f"❌ Error during deletion: {e}")
    finally:
        Session.remove()

if __name__ == "__main__":
    clear_data()
