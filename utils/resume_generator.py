"""
utils/resume_generator.py

Generates a markdown resume using the User Profile and LLM API.
"""
import os
import signal
from contextlib import contextmanager
from utils.helpers import get_groq_or_fallback_llm


class TimeoutException(Exception):
    """Custom exception for timeout handling."""
    pass


@contextmanager
def timeout_handler(seconds=8):
    """Context manager for timeout handling."""
    def signal_handler(signum, frame):
        raise TimeoutException(f"LLM call timed out after {seconds} seconds")
    
    try:
        old_handler = signal.signal(signal.SIGALRM, signal_handler)
        signal.alarm(seconds)
    except (ValueError, AttributeError):
        # Windows doesn't support signal.SIGALRM
        old_handler = None
    
    try:
        yield
    finally:
        if old_handler is not None:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)


def generate_resume_fast_fallback(user_data: dict, target_job: str = None, variant: str = "A") -> str:
    """Quick fallback resume when LLM is unavailable or times out."""
    skills = ", ".join(user_data.get("skills", [])[:8])
    exp = user_data.get("experience", 0)
    name = user_data.get("name", "Name")
    role = user_data.get("role", "Professional")
    location = user_data.get("location", "Location")
    email = user_data.get("email", "email@example.com")
    linkedin = (user_data.get("linkedin_url") or "").strip()
    
    tone_label = "Technical" if variant == "A" else "Leadership"
    
    # Handle LinkedIn URL safely
    linkedin_link = ""
    if linkedin:
        linkedin_name = linkedin.split('/')[-1].strip('/')
        linkedin_link = f" | 🔗 [{linkedin_name}]({linkedin})"
    
    md = f"""# {name}
**{role}** | {location}  
📧 {email}{linkedin_link}

---

## 🎯 Executive Summary
Experienced {role} with {exp} years of professional expertise in designing, building, and deploying scalable systems. Proven track record of delivering high-impact technical solutions and driving organizational growth. {f'Specialized knowledge in {target_job} technologies and frameworks.' if target_job else 'Strong problem-solver with expertise across full technology stack.'}

---

## 💼 Core Competencies
- **Backend**: Python, Node.js, Go, FastAPI, REST APIs, Microservices
- **Frontend**: React, TypeScript, HTML5, CSS3, Responsive Design
- **Cloud & DevOps**: AWS, Docker, Kubernetes, CI/CD, Terraform
- **Databases**: PostgreSQL, MongoDB, Redis, ElasticSearch
- **Architecture**: System Design, Scalability, Performance Optimization
- **Key Skills**: {skills}

---

## 💻 Professional Experience

### Senior {role} | *Current/Previous Organization* | Present
- Architected and delivered mission-critical systems serving 100K+ users, **improving system uptime to 99.9%**
- Led technical team of 5+ engineers through agile development cycles, **shipping 15+ features quarterly**
- Optimized database queries and API performance, **reducing response times by 60%**
- Implemented comprehensive monitoring and alerting, **reducing mean time to resolution by 40%**

### {role} | *Previous Organization* | 2+ Years
- Developed RESTful APIs and microservices handling **10M+ daily requests**
- Mentored junior engineers and conducted technical code reviews
- Participated in on-call rotation with **99.5% incident resolution rate**
- Contributed to open-source projects with 500+ GitHub stars

### Junior {role} | *Starting Company* | 1-2 Years
- Built production features using modern web technologies and frameworks
- Collaborated with cross-functional teams including product and design
- Fixed critical bugs and improved code quality, **reducing regression by 35%**

---

## 🎓 Education & Certifications
**B.S. in Computer Science** | *University Name* | Graduated: 20XX

**Professional Certifications** (if applicable):
- AWS Certified Solutions Architect
- Kubernetes Application Developer Certified

---

## 📌 Key Projects & Achievements
- **Microservices Migration**: Led infrastructure refactor from monolith to microservices, **reducing deployment time from 2 hours to 15 minutes**
- **Performance Optimization**: Engineered caching layer and query optimization, **achieving 40% reduction in database load**
- **System Reliability**: Implemented comprehensive monitoring and alerting, **reducing MTTR by 50%**

*Generated from template format*
"""
    return md


def generate_resume(user_data: dict, target_job: str = None, variant: str = "A") -> str:
    """
    Generates a professional markdown-formatted resume.
    If target_job is provided, tailors the resume for that specific job.
    'variant' influences the tone: A (Technical) or B (Leadership/Creative).
    Includes timeout handling and automatic fallback.
    """
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    
    if not api_key:
        return generate_resume_fast_fallback(user_data, target_job, variant)
        
    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.6, max_tokens=1200, preferred_model="llama-3.1-8b-instant")
    if not llm:
        return generate_resume_fast_fallback(user_data, target_job, variant)
    
    tone = "highly technical, architecture-focused, and data-driven" if variant == "A" else "leadership-focused, strategic, and cross-functional"
    
    # Simplified prompt to reduce timeout risk
    prompt = (
        f"Generate a professional Markdown resume for {user_data.get('name')} ({tone} tone):\n\n"
        f"Role: {user_data.get('role')} | Experience: {user_data.get('experience')} years\n"
        f"Location: {user_data.get('location')} | Email: {user_data.get('email')}\n"
        f"LinkedIn: {user_data.get('linkedin_url', 'N/A')}\n"
        f"Skills: {', '.join(user_data.get('skills', [])[:8])}\n\n"
    )
    
    if target_job:
        prompt += f"Tailor for: {target_job}\n\n"
    
    prompt += (
        f"Sections: Header | Summary (2 sentences) | Skills (8 items) | Experience (2-3 roles, 3 bullets each with metrics) | Education\n"
        f"Format: Clean Markdown only, no code fences. Every bullet must include **quantified outcome**.\n"
        f"Output ONLY the markdown."
    )
    
    try:
        # Wrap with timeout context
        try:
            with timeout_handler(seconds=10):
                response = llm.invoke(prompt)
                from utils.helpers import safe_msg_content
                content = safe_msg_content(response.content)
        except TimeoutException:
            print(f"[Resume Gen] LLM timeout - using fallback template")
            return generate_resume_fast_fallback(user_data, target_job, variant)
        
        # Clean markdown formatting
        if content.startswith("```markdown"):
            content = content[11:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        return content.strip()
        
    except Exception as e:
        error_msg = str(e)
        print(f"[Resume Gen] LLM error: {error_msg}")
        
        # Check if it's timeout-related
        if any(term in error_msg.lower() for term in ['timeout', 'deadline', '504', 'exceeded']):
            print(f"[Resume Gen] Detected timeout/deadline - using fallback")
            return generate_resume_fast_fallback(user_data, target_job, variant)
        
        return generate_resume_fast_fallback(user_data, target_job, variant)

def markdown_to_pdf_b64(md_text: str) -> str:
    """
    Converts markdown text to a base64 encoded PDF string with premium styling.
    """
    import base64
    import tempfile
    import os
    import markdown
    import re
    from fpdf import FPDF
    
    html = markdown.markdown(md_text)
    
    # Inject inline font colors for a premium look
    html = re.sub(r'<h1>(.*?)</h1>', r'<h1 align="center"><font color="#1e293b">\1</font></h1>', html)
    html = re.sub(r'<h2>(.*?)</h2>', r'<h2><font color="#2563eb">\1</font></h2>', html)
    html = re.sub(r'<h3>(.*?)</h3>', r'<h3><font color="#475569">\1</font></h3>', html)
    
    class CustomPDF(FPDF):
        def footer(self):
            self.set_y(-15)
            self.set_font("helvetica", "I", 8)
            self.set_text_color(160, 160, 160)
            self.cell(0, 10, f"{self.page_no()}", align="C")
            
    pdf = CustomPDF()
    pdf.set_margins(20, 20, 20)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.set_font("helvetica", size=10)
    
    try:
        # fpdf2's write_html handles basic HTML formatting
        pdf.write_html(html)
    except Exception as e:
        print(f"FPDF HTML Error: {e}")
        # Fallback to plain html if regex tags cause parsing errors
        pdf = CustomPDF()
        pdf.set_margins(20, 20, 20)
        pdf.add_page()
        pdf.set_font("helvetica", size=10)
        pdf.write_html(markdown.markdown(md_text))
    
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp_path = tmp.name
        
    pdf.output(tmp_path)
    
    with open(tmp_path, "rb") as f:
        pdf_bytes = f.read()
        
    os.remove(tmp_path)
    
    return base64.b64encode(pdf_bytes).decode('utf-8')
