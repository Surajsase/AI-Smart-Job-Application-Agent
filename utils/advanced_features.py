import os
from utils.helpers import get_groq_or_fallback_llm, safe_msg_content

def _get_llm():
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if api_key:
        return get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, preferred_model="llama-3.3-70b-versatile")
    return None

def generate_course_recommendations(missing_skills):
    if not missing_skills: return "No major skill gaps detected."
    llm = _get_llm()
    if not llm:
        return f"Mock Course Recommendations for {', '.join(missing_skills)}:\n- 📺 Search YouTube for '[Skill] Crash Course'\n- 🎓 Check Udemy for 'Complete [Skill] Bootcamp'"
    
    prompt = f"Provide 2-3 specific, actionable learning resources (like YouTube searches or Coursera courses) to learn these skills rapidly: {', '.join(missing_skills)}."
    try:
        resp = llm.invoke(prompt)
        return safe_msg_content(resp.content)
    except Exception as e:
        return f"Mock Course Recommendations for {', '.join(missing_skills)}:\n- 📺 Search YouTube for '[Skill] Crash Course'\n- 🎓 Check Udemy for 'Complete [Skill] Bootcamp'"

def generate_portfolio_html(user_data):
    llm = _get_llm()
    skills_badges = ''.join([f'<span class="bg-blue-600/30 text-blue-300 px-4 py-2 rounded-full text-sm font-semibold backdrop-blur-md border border-blue-500/30 shadow-lg">{s}</span>' for s in user_data.get('skills', ['Code'])])
    fallback_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{user_data.get('name', 'Portfolio')} — {user_data.get('role', 'Software Engineer')}</title>
<script src="https://cdn.tailwindcss.com"></script>
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;800&display=swap" rel="stylesheet">
<style>
    body {{ font-family: 'Plus Jakarta Sans', sans-serif; }}
</style>
</head>
<body class="bg-slate-950 text-white min-h-screen p-8 md:p-16 selection:bg-blue-500 selection:text-white bg-[radial-gradient(ellipse_80%_80%_at_50%_-20%,rgba(120,119,198,0.3),rgba(255,255,255,0))]">
    <div class="max-w-5xl mx-auto">
        <header class="text-center py-12 md:py-20 border-b border-slate-800/60 mb-12">
            <h1 class="text-5xl md:text-7xl font-extrabold mb-6 tracking-tight bg-clip-text text-transparent bg-gradient-to-r from-blue-400 via-indigo-400 to-purple-500">{user_data.get('name', 'Developer')}</h1>
            <h2 class="text-2xl md:text-3xl text-slate-300 font-semibold mb-6">{user_data.get('role', 'Software Engineer')}</h2>
            <p class="text-slate-400 max-w-2xl mx-auto text-lg leading-relaxed">Experienced professional specializing in high-performance software architecture, scalable backend systems, and modern web applications.</p>
        </header>
        
        <section class="mb-16">
            <h3 class="text-2xl font-bold mb-8 flex items-center gap-3"><span class="text-blue-500">⚡</span> Core Technical Expertise</h3>
            <div class="flex flex-wrap gap-3">
                {skills_badges}
            </div>
        </section>

        <section class="grid md:grid-cols-2 gap-8 mb-16">
            <div class="bg-slate-900/50 border border-slate-800/80 rounded-2xl p-8 backdrop-blur-xl shadow-2xl hover:border-slate-700/80 transition-all">
                <h4 class="text-xl font-bold mb-3 text-blue-400">Enterprise Microservice Architecture</h4>
                <p class="text-slate-400 leading-relaxed mb-4">Designed and deployed highly resilient, fault-tolerant backend services capable of handling millions of requests with sub-millisecond latency.</p>
                <div class="flex gap-2"><span class="text-xs bg-slate-800 text-slate-300 px-2 py-1 rounded">Kubernetes</span><span class="text-xs bg-slate-800 text-slate-300 px-2 py-1 rounded">Go</span></div>
            </div>
            <div class="bg-slate-900/50 border border-slate-800/80 rounded-2xl p-8 backdrop-blur-xl shadow-2xl hover:border-slate-700/80 transition-all">
                <h4 class="text-xl font-bold mb-3 text-purple-400">High-Performance Web Applications</h4>
                <p class="text-slate-400 leading-relaxed mb-4">Engineered fully responsive, state-of-the-art frontend applications utilizing modern framework mechanics and optimized rendering pipelines.</p>
                <div class="flex gap-2"><span class="text-xs bg-slate-800 text-slate-300 px-2 py-1 rounded">React</span><span class="text-xs bg-slate-800 text-slate-300 px-2 py-1 rounded">TypeScript</span></div>
            </div>
        </section>
        
        <footer class="bg-slate-900/40 border border-slate-800/60 rounded-2xl p-8 text-center backdrop-blur-md">
            <h3 class="text-2xl font-bold mb-4">Let's Build Something Great Together</h3>
            <p class="text-slate-400 mb-6">Currently open for senior technical roles and innovative project collaborations.</p>
            <a href="mailto:{user_data.get('email', '')}" class="inline-block bg-gradient-to-r from-blue-500 to-indigo-600 hover:from-blue-600 hover:to-indigo-700 text-white font-bold px-8 py-4 rounded-xl shadow-lg shadow-blue-500/25 transition-all transform hover:-translate-y-0.5">Contact Me</a>
        </footer>
    </div>
</body>
</html>"""

    if not llm:
        return fallback_html

    prompt = f"""You are an elite frontend designer and Staff Software Engineer. Generate a stunning, premium, one-page Portfolio Website in single HTML format (with Tailwind CSS via CDN) for the candidate below.

Candidate Details:
- Name: {user_data.get('name')}
- Role: {user_data.get('role')}
- Email: {user_data.get('email')}
- Experience: {user_data.get('experience')} years
- Skills: {', '.join(user_data.get('skills', []))}

Requirements:
1. Use dark mode aesthetics with sleek gradients, glassmorphism cards (`backdrop-blur-md bg-slate-900/50 border border-slate-800`), and modern typography (Plus Jakarta Sans).
2. Sections: Hero (Title, Bio, Call to Action), Skills Grid (Beautiful badges), Featured Projects (Generate 3 realistic, impressive project cards based on their skills), and Contact Me footer.
3. Return ONLY the raw HTML code starting with <!DOCTYPE html> and ending with </html>. Do not include markdown code fence formatting."""
    try:
        resp = llm.invoke(prompt)
        content = safe_msg_content(resp.content)
        # Strip markdown fences if present
        if content.startswith("```html"):
            content = content[7:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        return content.strip()
    except Exception as e:
        return fallback_html

def analyze_offer_letter(offer_text):
    llm = _get_llm()
    if not llm: return "Mock Analysis: Looks like a standard offer. Ensure you check the vesting cliff on any equity and watch out for non-competes."
    
    prompt = f"Act as an expert tech career lawyer and salary negotiator. Analyze this offer letter text. Flag any red flags (non-competes, bad equity terms), and provide 3 aggressive but polite counter-offer arguments: \n\n{offer_text}"
    try:
        resp = llm.invoke(prompt)
        return safe_msg_content(resp.content)
    except Exception as e:
        return "Mock Analysis: Looks like a standard offer. Ensure you check the vesting cliff on any equity and watch out for non-competes."

def generate_company_cheat_sheet(company_name):
    llm = _get_llm()
    if not llm: return f"Mock Cheat Sheet for {company_name}:\n- Culture: Fast-paced\n- Financials: Stable\n- Red flags: High turnover reported recently."
    
    prompt = f"Act as an insider corporate researcher. Generate a 1-page tactical cheat sheet for an interviewee talking to {company_name}. Cover their recent news, presumed tech stack, company culture, and what traits they value most in employees."
    try:
        resp = llm.invoke(prompt)
        return safe_msg_content(resp.content)
    except Exception as e:
        return f"Mock Cheat Sheet for {company_name}:\n- Culture: Fast-paced\n- Financials: Stable\n- Red flags: High turnover reported recently."
