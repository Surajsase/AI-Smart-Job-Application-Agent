import sqlite3
conn = sqlite3.connect('data/jobs.db')
cur = conn.cursor()
# Check applications with job join to see what 'link' looks like
cur.execute("""
    SELECT a.id, a.job_id, a.status, a.match_score, j.link, j.title, j.source
    FROM applications a
    JOIN jobs j ON a.job_id = j.id
    LIMIT 5
""")
for r in cur.fetchall():
    print(f"app_id={r[0]}, job_id={r[1]}, status={r[2]}, score={r[3]}, link={r[4]}, title={r[5][:40]}, source={r[6]}")
conn.close()
