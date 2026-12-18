
import pandas as pd
from ddgs import DDGS
import time
import re

roles = ['software engineer', 'python developer', 'data scientist', 'react developer', 'devops engineer', 'machine learning']
jobs = []

print('Generating fresh Naukri dataset...')
for role in roles:
    print(f'Fetching for {role}...')
    try:
        results = DDGS().text(f'site:naukri.com/job-listings {role}', max_results=20)
        for r in results:
            url = r.get('href', '')
            if 'naukri.com/job-listings' not in url:
                continue
            
            # URL format: job-listings-python-developer-extramarks-education-noida-1-to-2-years-110425007546
            # Extract basic info
            match = re.search(r'job-listings-(.*?)-(\d+-to-\d+-years)-', url)
            if match:
                parts = match.group(1).split('-')
                # Rough heuristic: last part before experience is location, before that company, before that title
                # We can also just use the search snippet
                title = r.get('title', '').split('|')[0].strip()
                desc = r.get('body', '')
                
                jobs.append({
                    'title': title,
                    'companyName': 'See link for details',
                    'location': 'India',
                    'tagsAndSkills': role,
                    'experience': match.group(2).replace('-', ' '),
                    'salary': 'Not disclosed',
                    'jdURL': url,
                    'jobDescription': desc
                })
            else:
                title = r.get('title', '').split('|')[0].strip()
                jobs.append({
                    'title': title,
                    'companyName': 'See link for details',
                    'location': 'India',
                    'tagsAndSkills': role,
                    'experience': 'Not specified',
                    'salary': 'Not disclosed',
                    'jdURL': url,
                    'jobDescription': r.get('body', '')
                })
    except Exception as e:
        print(f'Error for {role}: {e}')
    time.sleep(2)

df = pd.DataFrame(jobs)
df.to_csv('naukri_fresh_dataset.csv', index=False)
print(f'Saved {len(df)} jobs to naukri_fresh_dataset.csv')

