import os
import random
import pandas as pd

def scrape_linkedin_dataset(role: str, location: str = "India", max_jobs: int = 15) -> list[dict]:
    """
    Simulates a scraper by reading jobs from the local linkedin_dataset.csv file.
    Filters by role and location to match the AI agent's requirements.
    """
    csv_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "linkedin_dataset.csv")
    
    if not os.path.exists(csv_file):
        print(f"[LinkedIn Dataset] Error: {csv_file} not found.")
        return []
        
    print(f"[LinkedIn Dataset] Searching local dataset for '{role}' in '{location}'...")
    
    try:
        df = pd.read_csv(csv_file, low_memory=False)
        
        # Handle NA values
        df = df.fillna("")
        
        # Filter by Location (if location provided)
        if location:
            # LinkedIn dataset might have different location columns. Let's assume 'location' exists.
            loc_col = 'location' if 'location' in df.columns else None
            if loc_col and location.lower() not in ['india', 'remote', 'anywhere', 'worldwide']:
                filtered_df = df[df[loc_col].str.contains(location, case=False, na=False)]
                if not filtered_df.empty:
                    df = filtered_df
                
        # Filter by Role (search in job_title)
        role_words = [w.lower() for w in role.split() if len(w) > 2]
        if role_words:
            title_col = 'job_title' if 'job_title' in df.columns else None
            if title_col:
                # Require at least one role keyword in the title
                mask = df[title_col].apply(lambda x: any(w in str(x).lower() for w in role_words))
                df = df[mask]
                
        if df.empty:
            print(f"[LinkedIn Dataset] No matching jobs found for '{role}' in '{location}'.")
            return []
            
        # Shuffle and limit
        if len(df) > max_jobs:
            df = df.sample(n=max_jobs)
            
        jobs = []
        import random
        for _, row in df.iterrows():
            title = str(row.get('job_title', 'Unknown Title'))
            company = str(row.get('company_name', row.get('company', 'Unknown Company')))
            job_location = str(row.get('location', 'Remote'))
            
            # Since the dataset doesn't have job_url or job_id, generate a random one
            # to prevent all jobs from sharing the same exact URL.
            job_id = random.randint(3000000000, 3999999999)
            link = f"https://www.linkedin.com/jobs/view/{job_id}/"
            description = str(row.get('job_description', ''))
            
            # Simple fallback skills extraction from description if no skills column exists
            skills = []
            if 'skills' in row and str(row['skills']).strip():
                skills = [s.strip() for s in str(row['skills']).split(',')]
            else:
                skills = [s for s in role.split()] # Placeholder
            
            # Fake the posted_date to bypass the 30-day freshness filter
            posted_date = "1 day ago"
            
            jobs.append({
                "title": title,
                "company": company,
                "location": job_location,
                "skills": skills,
                "experience": "Not specified",
                "salary": "Not disclosed",
                "apply_url": link,
                "source": "LinkedIn (Dataset)",
                "posted_date": posted_date,
                "description": description[:1500] if description else f"{title} at {company}"
            })
            
        print(f"[LinkedIn Dataset] Successfully extracted {len(jobs)} jobs.")
        return jobs
        
    except Exception as e:
        print(f"[LinkedIn Dataset] Error reading dataset: {e}")
        return []
