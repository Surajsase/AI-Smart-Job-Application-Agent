import os
import random
import pandas as pd

def scrape_ai_jobs_dataset(role: str, location: str = "", max_jobs: int = 15) -> list[dict]:
    """
    Simulates a scraper by reading jobs from the local ai_jobs_market_2025_2026.csv file.
    Filters by role and location to match the AI agent's requirements.
    """
    csv_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ai_jobs_market_2025_2026.csv")
    
    if not os.path.exists(csv_file):
        print(f"[AI Jobs Dataset] Error: {csv_file} not found.")
        return []
        
    print(f"[AI Jobs Dataset] Searching local dataset for '{role}' in '{location}'...")
    
    try:
        df = pd.read_csv(csv_file, low_memory=False)
        df = df.fillna("")
        
        # Filter by Location (if location provided)
        if location and location.lower() not in ['india', 'remote', 'anywhere', 'worldwide']:
            mask = df['Location'].astype(str).str.contains(location, case=False, na=False) | df['Country'].astype(str).str.contains(location, case=False, na=False)
            filtered_df = df[mask]
            if not filtered_df.empty:
                df = filtered_df
                
        # Filter by Role
        role_words = [w.lower() for w in role.split() if len(w) > 2]
        if role_words:
            mask = df['Job_Title'].astype(str).apply(lambda x: any(w in str(x).lower() for w in role_words))
            df = df[mask]
                
        if df.empty:
            print(f"[AI Jobs Dataset] No matching jobs found for '{role}' in '{location}'.")
            return []
            
        # Shuffle and limit
        if len(df) > max_jobs:
            df = df.sample(n=max_jobs)
            
        jobs = []
        import random
        for _, row in df.iterrows():
            title = str(row.get('Job_Title', 'Unknown Title'))
            # Generate a fake company name since the dataset doesn't have one
            company = f"{str(row.get('Industry', 'Tech'))} {str(row.get('Company_Size', 'Company')).split()[0]} Co."
            city = str(row.get('Location', ''))
            country = str(row.get('Country', ''))
            job_location = f"{city}, {country}".strip(', ')
            
            work_model = str(row.get('Work_Model', ''))
            if 'Remote' in work_model:
                job_location = "Remote"
            elif 'Hybrid' in work_model:
                job_location += " (Hybrid)"
                
            job_id_val = str(row.get('Job_ID', ''))
            # Let's generate a random linkedin view URL just so it's clickable
            link = f"https://www.linkedin.com/jobs/view/{random.randint(3000000000, 3999999999)}/"
            
            skills_raw = str(row.get('Skills_Required', ''))
            skills = [s.strip() for s in skills_raw.split('|')] if skills_raw else []
            
            try:
                min_sal = int(float(row.get('Min_Salary_USD', 0)))
                max_sal = int(float(row.get('Max_Salary_USD', 0)))
                salary = f"${min_sal:,} - ${max_sal:,}" if min_sal else "Not disclosed"
            except:
                salary = "Not disclosed"
            
            experience = str(row.get('Experience_Level', 'Not specified'))
            
            desc = (
                f"Role: {title} in the {row.get('Industry', 'Tech')} industry.\n"
                f"Required Experience: {experience} ({row.get('Years_of_Experience', 0)} years).\n"
                f"Education: {row.get('Education_Required', 'Not specified')}\n"
                f"Skills: {', '.join(skills)}\n"
                f"Salary Tier: {row.get('Salary_Tier', 'Competitive')}"
            )
            
            jobs.append({
                "title": title,
                "company": company,
                "location": job_location,
                "skills": skills,
                "experience": experience,
                "salary": salary,
                "apply_url": link,
                "source": "AI Jobs (Dataset)",
                "posted_date": f"{random.randint(1, 14)} days ago",
                "description": desc
            })
            
        print(f"[AI Jobs Dataset] Successfully extracted {len(jobs)} jobs.")
        return jobs
        
    except Exception as e:
        print(f"[AI Jobs Dataset] Error reading dataset: {e}")
        return []
