import sqlite3

db_path = 'database/jobs.db'
conn = sqlite3.connect(db_path)
c = conn.cursor()

c.execute('SELECT count(*) FROM jobs')
print('Total jobs before cleanup:', c.fetchone()[0])

indian_sources = ['naukri', 'linkedin jobs', 'internshala', 'cutshort', 'instahyre', 'foundit', 'timesjobs', 'naukri.com', 'linkedin']
sources_str = ','.join(f'"{s}"' for s in indian_sources)
c.execute(f'DELETE FROM jobs WHERE lower(source) NOT IN ({sources_str})')
deleted = c.rowcount
conn.commit()

c.execute('SELECT count(*) FROM jobs')
print('Total jobs after cleanup:', c.fetchone()[0])
print(f'Deleted {deleted} global/old jobs from DB')
conn.close()
