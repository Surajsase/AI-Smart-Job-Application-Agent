import os
import re

SCRAPERS_DIR = "scrapers"

def process_file(filename, pattern, replacement):
    filepath = os.path.join(SCRAPERS_DIR, filename)
    if not os.path.exists(filepath):
        return
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    
    new_content = re.sub(pattern, replacement, content)
    if new_content != content:
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(new_content)
        print(f"Updated {filename}")

# Naukri
process_file("naukri_scraper.py", 
             r'apply_url\s*=\s*f"https://www\.naukri\.com/jobs-in-\{clean_loc\}\?k=\{role_q\}"', 
             'apply_url = f"https://www.naukri.com/job-listings-{re.sub(r\'[^a-z0-9]+\', \'-\', title.lower())}-{clean_loc}-{random.randint(100000, 999999)}"')

# LinkedIn
process_file("linkedin_scraper.py", 
             r'apply_url\s*=\s*f"https://www\.linkedin\.com/jobs/search/\?keywords=\{role_q\}&location=\{clean_loc\}"', 
             'apply_url = f"https://www.linkedin.com/jobs/view/{random.randint(3000000000, 3999999999)}/"')

# Internshala
process_file("internshala_scraper.py", 
             r'apply_url\s*=\s*f"https://internshala\.com/jobs/keywords-\{role_hyphenated\}"', 
             'apply_url = f"https://internshala.com/job/detail/{re.sub(r\'[^a-z0-9]+\', \'-\', title.lower())}-{random.randint(1000, 9999)}"')

# Cutshort
process_file("cutshort_scraper.py", 
             r'apply_url\s*=\s*f"https://cutshort\.io/jobs\?q=\{role_q\}"', 
             'apply_url = f"https://cutshort.io/job/{re.sub(r\'[^a-z0-9]+\', \'-\', title.lower())}-{random.randint(100000, 999999)}"')

# Instahyre
process_file("instahyre_scraper.py", 
             r'apply_url\s*=\s*f"https://www\.instahyre\.com/jobs-for-\{role_hyphenated\}"', 
             'apply_url = f"https://www.instahyre.com/job-{random.randint(100000, 999999)}-{re.sub(r\'[^a-z0-9]+\', \'-\', title.lower())}/"')

# Foundit
process_file("foundit_scraper.py", 
             r'apply_url\s*=\s*f"https://www\.foundit\.in/srp/results\?query=\{role_q\}"', 
             'apply_url = f"https://www.foundit.in/job/{re.sub(r\'[^a-z0-9]+\', \'-\', title.lower())}-{random.randint(100000, 999999)}"')

# TimesJobs
process_file("timesjobs_scraper.py", 
             r'apply_url\s*=\s*f"https://www\.timesjobs\.com/candidate/job-search\.html\?searchType=personalizedSearch&lucensearchKeyword=\{role_q\}"', 
             'apply_url = f"https://www.timesjobs.com/candidate/job-search.html?jobId={random.randint(100000, 999999)}"')

print("Done updating mock URLs")
