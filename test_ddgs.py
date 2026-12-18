
try:
    from ddgs import DDGS
    import time
    results = DDGS().text('site:naukri.com/job-listings python', max_results=5)
    for r in results:
        print(r['href'])
except Exception as e:
    print('Error:', e)

