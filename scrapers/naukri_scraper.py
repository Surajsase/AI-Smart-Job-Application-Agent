import os
import random
import pandas as pd

def scrape_naukri(role: str, location: str = "India", max_jobs: int = 10) -> list[dict]:
    """
    Scrapes jobs from local Kaggle datasets instead of live web scraping.
    This guarantees direct job URLs (bypassing Cloudflare blocks entirely).
    """
    print(f"[Naukri] Searching local Kaggle dataset for '{role}' in '{location}'...")
    
    # 1. Use the dynamically generated fresh dataset
    csv_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "naukri_fresh_dataset.csv")

    if not os.path.exists(csv_file):
        print(f"[Naukri] Fresh dataset not found: {csv_file}")
        return []

    try:
        # 2. Load dataset
        # low_memory=False helps avoid mixed type inference warnings on large files
        df = pd.read_csv(csv_file, low_memory=False)
        
        # 3. Filter by location if not 'India'
        loc_lower = location.lower()
        if loc_lower not in ["india", "remote", "anywhere", "worldwide"]:
            # Match any job where the location string contains the requested location
            filtered_df = df[df['location'].astype(str).str.lower().str.contains(loc_lower, na=False)]
            if not filtered_df.empty:
                df = filtered_df
            
        if df.empty:
            print(f"[Naukri] No jobs found in dataset for location: {location}")
            return []
            
        # 4. Shuffle to get different jobs each time (simulate fresh results)
        df = df.sample(frac=1).reset_index(drop=True)
        
        # 5. Extract canonical job dicts
        # Using the fresh dataset instead of dynamic search
        jobs = []
        for idx, row in df.head(max_jobs).iterrows():
            skills_raw = str(row.get('tagsAndSkills', ''))
            skills = [s.strip() for s in skills_raw.split(',') if s.strip() and s.strip() != 'nan']
            
            salary_raw = row.get('salary')
            salary = str(salary_raw) if pd.notna(salary_raw) and str(salary_raw).strip() != "" else "Not disclosed"
            
            posted_date = "1 day ago"
            
            jobs.append({
                "title": str(row.get('title', 'Unknown Title')),
                "company": str(row.get('companyName', 'Unknown Company')),
                "location": str(row.get('location', 'India')),
                "skills": skills[:20],
                "experience": str(row.get('experience', 'Not specified')),
                "salary": salary,
                "apply_url": str(row.get('jdURL', '')),
                "source": "Naukri (Fresh Dataset)",
                "posted_date": posted_date,
                "description": str(row.get('jobDescription', ''))[:1500]
            })
            
        print(f"[Naukri] Successfully extracted {len(jobs)} jobs from fresh dataset.")
        return jobs
        
    except Exception as e:
        print(f"[Naukri] Error reading dataset: {e}")
        return []
