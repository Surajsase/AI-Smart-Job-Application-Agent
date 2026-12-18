"""
utils/resume_parser.py

Handles PDF and Docx text extraction and calls the LLM to parse, evaluate, and optimize resumes and LinkedIn profiles.
"""
import os
import json
import re
import io
import pypdf
import docx
from utils.helpers import get_groq_or_fallback_llm, safe_msg_content

def extract_text_from_pdf(pdf_file) -> str:
    """
    Extracts text from a PDF file.
    pdf_file can be a file path or a file-like object (e.g. BytesIO from Streamlit file uploader).
    """
    try:
        reader = pypdf.PdfReader(pdf_file)
        text = ""
        for i, page in enumerate(reader.pages):
            page_text = page.extract_text()
            if page_text:
                text += f"--- Page {i+1} ---\n" + page_text + "\n"
        return text.strip()
    except Exception as e:
        print(f"Error extracting text from PDF: {e}")
        return ""

def extract_text_from_docx(docx_file) -> str:
    """
    Extracts text from a DOCX file.
    docx_file can be a file path or a file-like object.
    """
    try:
        doc = docx.Document(docx_file)
        text_parts = []
        
        # Extract text from paragraphs
        for para in doc.paragraphs:
            if para.text.strip():
                text_parts.append(para.text)
                
        # Extract text from tables
        for table in doc.tables:
            for row in table.rows:
                row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_text:
                    text_parts.append(" | ".join(row_text))
                    
        return "\n".join(text_parts).strip()
    except Exception as e:
        print(f"Error extracting text from DOCX: {e}")
        return ""

def parse_and_evaluate_resume(resume_text: str, target_role: str = None) -> dict:
    """
    Invokes the LLM to parse candidate details and evaluate the resume text.
    Returns a dictionary with 'profile' and 'evaluation' keys.
    """
    # Ensure env variables are loaded
    from utils.helpers import load_env
    load_env()
    
    # Quick sanity check
    if not resume_text or not resume_text.strip():
        return get_fallback_resume_data("Uploaded resume contains no readable text.")
        
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return get_fallback_resume_data(
            "API Key missing. Cannot run AI parser/evaluator. Please configure environment keys.",
            resume_text=resume_text,
            target_role=target_role
        )

    # We want a temperature of 0.2 for structured parsing to ensure high fidelity
    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.2, max_tokens=2048)
    if not llm:
        return get_fallback_resume_data("LLM initialization failed.", resume_text=resume_text, target_role=target_role)

    prompt = f"""You are an advanced AI Resume Parser and Career Coach.
Analyze the following resume text.
If a target role is provided, evaluate the resume specifically against that role: "{target_role or 'General Candidate'}".

Your output must be a single valid JSON object containing exactly the keys "profile" and "evaluation". Do not include any markdown code blocks or surrounding conversational text.

Expected JSON schema:
{{
  "profile": {{
    "name": "Candidate Name (or empty string if not found)",
    "target_role": "Target role or parsed job title",
    "location": "Candidate location, city, country, or remote",
    "experience": 3,  // Integer representing total years of experience. Estimate from work history.
    "skills": ["Skill 1", "Skill 2", ...], // List of up to 15 key technical or domain skills
    "linkedin_url": "LinkedIn URL if found, or empty string",
    "github_url": "GitHub / Portfolio URL if found, or empty string"
  }},
  "evaluation": {{
    "score": 75, // Integer between 0 and 100 representing ATS match / compatibility score
    "score_breakdown": {{
      "formatting": 80, // Score for formatting, structure and clarity (0-100)
      "keywords": 70,   // Score for target role keyword optimization (0-100)
      "metrics": 60,    // Score for presence of quantified achievements/metrics (0-100)
      "experience": 85  // Score for experience alignment with target role (0-100)
    }},
    "summary": "Short 2-3 sentence overview of the resume quality and general impressions.",
    "strengths": [
      "Strength 1 (e.g. Good action verbs, strong metrics)",
      "Strength 2 (e.g. Well-defined technical stack)",
      ...
    ],
    "improvements": [
      "Improvement 1 (e.g. Missing LinkedIn link)",
      "Improvement 2 (e.g. Add quantified achievements/metrics in experience section)",
      ...
    ],
    "matching_skills": ["SkillA", "SkillB", ...], // Skills in the resume matching the target role (up to 8)
    "missing_skills": ["SkillX", "SkillY", ...], // Recommended skills for target role missing in the resume (up to 8)
    "detailed_report": "A detailed feedback report in Markdown format. Cover topics like formatting, missing sections, keyword suggestions, structure, and readability."
  }}
}}

Resume text:
\"\"\"
{resume_text}
\"\"\"

Output ONLY the JSON object.
"""

    try:
        response = llm.invoke(prompt)
        content = safe_msg_content(response.content)
        
        # Clean formatting and extract JSON robustly using regex
        content = content.strip()
        json_match = re.search(r'(\{.*\})', content, re.DOTALL)
        if json_match:
            content_json = json_match.group(1)
        else:
            content_json = content
            
        parsed_data = json.loads(content_json)
        
        # Validate structure
        if "profile" not in parsed_data or "evaluation" not in parsed_data:
            raise KeyError("JSON missing required root keys ('profile' or 'evaluation')")
            
        # Guarantee field types
        profile = parsed_data["profile"]
        profile["name"] = str(profile.get("name", ""))
        profile["target_role"] = str(profile.get("target_role", ""))
        profile["location"] = str(profile.get("location", ""))
        try:
            profile["experience"] = int(profile.get("experience", 0))
        except (ValueError, TypeError):
            profile["experience"] = 0
        if not isinstance(profile.get("skills"), list):
            profile["skills"] = []
        profile["skills"] = [str(s) for s in profile["skills"]]
        profile["linkedin_url"] = str(profile.get("linkedin_url", ""))
        profile["github_url"] = str(profile.get("github_url", ""))
        
        eval_data = parsed_data["evaluation"]
        try:
            eval_data["score"] = int(eval_data.get("score", 70))
        except (ValueError, TypeError):
            eval_data["score"] = 70
            
        # Score breakdown defaults
        breakdown = eval_data.get("score_breakdown", {})
        if not isinstance(breakdown, dict):
            breakdown = {}
        eval_data["score_breakdown"] = {
            "formatting": int(breakdown.get("formatting", 70)),
            "keywords": int(breakdown.get("keywords", 70)),
            "metrics": int(breakdown.get("metrics", 60)),
            "experience": int(breakdown.get("experience", 75))
        }
            
        eval_data["summary"] = str(eval_data.get("summary", ""))
        if not isinstance(eval_data.get("strengths"), list):
            eval_data["strengths"] = ["Well-structured technical content"]
        eval_data["strengths"] = [str(s) for s in eval_data["strengths"]]
        if not isinstance(eval_data.get("improvements"), list):
            eval_data["improvements"] = ["Add more quantified metrics"]
        eval_data["improvements"] = [str(s) for s in eval_data["improvements"]]
        
        if not isinstance(eval_data.get("matching_skills"), list):
            eval_data["matching_skills"] = []
        eval_data["matching_skills"] = [str(s) for s in eval_data["matching_skills"]]
        
        if not isinstance(eval_data.get("missing_skills"), list):
            eval_data["missing_skills"] = []
        eval_data["missing_skills"] = [str(s) for s in eval_data["missing_skills"]]
        
        eval_data["detailed_report"] = str(eval_data.get("detailed_report", "No detailed report provided."))
        
        return parsed_data

    except Exception as e:
        import traceback
        print(f"Failed to parse resume with LLM: {e}")
        try:
            with open("resume_parser_debug.log", "a", encoding="utf-8") as f:
                f.write("--- ERROR ATTEMPT ---\n")
                f.write(f"API Key present: {bool(api_key)}\n")
                f.write(f"Exception: {str(e)}\n")
                f.write(traceback.format_exc() + "\n\n")
        except Exception as log_err:
            print(f"Failed to write to debug log: {log_err}")
        return get_fallback_resume_data(f"AI parsing error: {str(e)}", resume_text=resume_text, target_role=target_role)

def get_fallback_resume_data(message: str, resume_text: str = "", target_role: str = None) -> dict:
    """
    Helper to return a structured dictionary with basic parsing via heuristics when LLM fails or is missing.
    """
    # Extracted links via regex
    linkedin = ""
    github = ""
    emails = []
    
    if resume_text:
        linkedin_match = re.search(r'(https?://(www\.)?linkedin\.com/in/[a-zA-Z0-9_-]+/??)', resume_text, re.IGNORECASE)
        if linkedin_match:
            linkedin = linkedin_match.group(1)
            
        github_match = re.search(r'(https?://(www\.)?github\.com/[a-zA-Z0-9_-]+/??)', resume_text, re.IGNORECASE)
        if github_match:
            github = github_match.group(1)
            
        email_match = re.findall(r'[\w\.-]+@[\w\.-]+\.\w+', resume_text)
        if email_match:
            emails = email_match
            
    # Heuristics for skills
    common_skills = ["python", "java", "c++", "javascript", "react", "node", "sql", "aws", "docker", "kubernetes", "git", "machine learning", "data science"]
    found_skills = []
    for skill in common_skills:
        if re.search(r'\b' + re.escape(skill) + r'\b', resume_text, re.IGNORECASE):
            found_skills.append(skill.capitalize())

    # Build fallback report
    score = 60 if resume_text else 30
    detailed_report = f"""### ⚠️ Fallback Resume Analysis
{message}

We extracted basic details using heuristic text matching:
* **Emails Found**: {", ".join(emails) if emails else "None"}
* **Extracted LinkedIn**: {linkedin or "Not detected"}
* **Extracted GitHub**: {github or "Not detected"}
* **Keywords Detected**: {", ".join(found_skills) if found_skills else "None"}
"""

    return {
        "profile": {
            "name": emails[0].split("@")[0].title() if emails else "",
            "target_role": target_role or "Software Engineer",
            "location": "Not detected",
            "experience": 2,
            "skills": found_skills if found_skills else ["Python", "Software Engineering"],
            "linkedin_url": linkedin,
            "github_url": github
        },
        "evaluation": {
            "score": score,
            "score_breakdown": {
                "formatting": 60,
                "keywords": 55,
                "metrics": 40,
                "experience": 65
            },
            "summary": "Heuristic fallback evaluation generated due to parsing constraints.",
            "strengths": ["Basic links and contact info found" if (linkedin or emails) else "Readable plain text format"],
            "improvements": ["Upload resume with clearly formatted section headers", "Verify API connection for detailed AI breakdown"],
            "matching_skills": found_skills,
            "missing_skills": ["System Design", "Cloud Infrastructure"],
            "detailed_report": detailed_report
        }
    }

def optimize_bullet_point(bullet: str, target_role: str) -> str:
    """
    Optimizes a single resume bullet point using the Google X-Y-Z formula.
    """
    # Ensure env variables are loaded
    from utils.helpers import load_env
    load_env()
    
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return f"**Optimized**: Built software systems to handle users, increasing efficiency by **15%** using technical tools. *(Heuristic optimization - please configure API keys)*"
        
    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.7, max_tokens=300)
    if not llm:
        return f"**Optimized**: Built software systems to handle users, increasing efficiency by **15%** using technical tools. *(LLM Offline)*"
        
    prompt = f"""You are a professional resume writer and career coach.
Optimize the following resume bullet point using the Google X-Y-Z formula: "Accomplished [X] as measured by [Y], by doing [Z]".
Make sure to inject strong, professional action verbs and suggest realistic quantified metrics (if none are provided, make reasonable estimations/placeholders like 'improved load times by 40%' or 'saved 15 hours weekly').

Target Role: {target_role or 'Software Engineer'}
Original Bullet Point: "{bullet}"

Output only the rewritten bullet point, and wrap the action verb and the metrics/quantified outcome in markdown bold. Do not add any conversational text or surrounding quotes.
"""
    try:
        response = llm.invoke(prompt)
        content = safe_msg_content(response.content).strip()
        return content
    except Exception as e:
        print(f"Error optimizing bullet point: {e}")
        return f"**Optimized**: Accomplished key achievements in **{target_role}** role, delivering **20% improvement** by implementing professional practices."

def generate_recruiter_pitch(user_data: dict, company: str, job_title: str) -> dict:
    """
    Generates cold email and InMail pitches for recruiters.
    """
    # Ensure env variables are loaded
    from utils.helpers import load_env
    load_env()
    
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return {
            "cold_email": "Subject: Application for Job\n\nDear Recruiter,\n\nI am interested in this job.",
            "inmail_message": "Hi, I am interested in your open role."
        }
        
    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.6, max_tokens=1000)
    if not llm:
        return {
            "cold_email": "Subject: Application for Job\n\nDear Recruiter,\n\nI am interested in this job.",
            "inmail_message": "Hi, I am interested in your open role."
        }
        
    prompt = f"""You are an expert career counselor.
Draft a highly compelling cold email and a short LinkedIn InMail message for a candidate applying to a company.

Candidate Profile:
Name: {user_data.get('name')}
Target Role: {user_data.get('role') or user_data.get('target_role')}
Experience: {user_data.get('experience')} years
Skills: {', '.join(user_data.get('skills', []))}
LinkedIn: {user_data.get('linkedin_url', 'N/A')}

Target Outreach details:
Company: {company}
Target Job Title: {job_title}

Your output must be a single valid JSON object containing exactly the keys "cold_email" and "inmail_message". Both should be formatted in clean markdown.

Expected JSON schema:
{{
  "cold_email": "Subject: ...\\n\\nDear ...",
  "inmail_message": "Hi ... (concise LinkedIn message, max 150 words)"
}}

Output ONLY the JSON object.
"""
    try:
        response = llm.invoke(prompt)
        content = safe_msg_content(response.content).strip()
        
        json_match = re.search(r'(\{.*\})', content, re.DOTALL)
        if json_match:
            content_json = json_match.group(1)
        else:
            content_json = content
            
        parsed = json.loads(content_json)
        return {
            "cold_email": str(parsed.get("cold_email", "")),
            "inmail_message": str(parsed.get("inmail_message", ""))
        }
    except Exception as e:
        print(f"Error generating outreach pitch: {e}")
        return {
            "cold_email": f"Subject: Passionate {user_data.get('role') or 'Engineer'} exploring roles at {company}\n\nDear hiring team,\n\nI am {user_data.get('name')}, with {user_data.get('experience')} years of experience in technical fields. I would love to connect about the open {job_title} role.",
            "inmail_message": f"Hi there, I saw you recruit for {company}. I am {user_data.get('name')}, a {user_data.get('role')} with {user_data.get('experience')} years of experience. Would love to briefly connect."
        }

def generate_linkedin_optimizations(user_data: dict) -> dict:
    """
    Generates professional headlines and a compelling summary for LinkedIn.
    """
    # Ensure env variables are loaded
    from utils.helpers import load_env
    load_env()
    
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return {
            "headlines": ["Headline 1", "Headline 2", "Headline 3"],
            "about_summary": "Professional summary."
        }
        
    llm = get_groq_or_fallback_llm(api_key=api_key, temperature=0.6, max_tokens=1000)
    if not llm:
        return {
            "headlines": ["Headline 1", "Headline 2", "Headline 3"],
            "about_summary": "Professional summary."
        }
        
    prompt = f"""You are a personal branding expert.
Based on the candidate's profile details, generate three high-impact LinkedIn headlines and a compelling "About" bio summary.

Candidate Profile:
Name: {user_data.get('name')}
Target Role: {user_data.get('role') or user_data.get('target_role')}
Experience: {user_data.get('experience')} years
Skills: {', '.join(user_data.get('skills', []))}

Your output must be a single valid JSON object containing exactly the keys "headlines" (list of 3 strings) and "about_summary" (markdown formatted bio).

Expected JSON schema:
{{
  "headlines": [
    "Headline option 1 (e.g. Senior Software Engineer | Specializing in ...)",
    "Headline option 2",
    "Headline option 3"
  ],
  "about_summary": "Markdown bio..."
}}

Output ONLY the JSON object.
"""
    try:
        response = llm.invoke(prompt)
        content = safe_msg_content(response.content).strip()
        
        json_match = re.search(r'(\{.*\})', content, re.DOTALL)
        if json_match:
            content_json = json_match.group(1)
        else:
            content_json = content
            
        parsed = json.loads(content_json)
        return {
            "headlines": list(parsed.get("headlines", [])),
            "about_summary": str(parsed.get("about_summary", ""))
        }
    except Exception as e:
        print(f"Error generating LinkedIn optimizations: {e}")
        role = user_data.get('role') or user_data.get('target_role') or 'Professional'
        return {
            "headlines": [
                f"{role} specializing in {', '.join(user_data.get('skills', [])[:3])}",
                f"{role} | {user_data.get('experience')}+ Years Experience | Building scalable solutions",
                f"Passionate {role} | Driving engineering excellence in tech"
            ],
            "about_summary": f"I am a results-oriented {role} with {user_data.get('experience')} years of experience. My core expertise covers {', '.join(user_data.get('skills', []))}."
        }
