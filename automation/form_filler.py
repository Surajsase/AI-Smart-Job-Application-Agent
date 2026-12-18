"""
automation/form_filler.py
──────────────────────────
AI-powered DOM form detection and intelligent form filling.
Uses Gemini/Claude to answer custom application questions contextually.
"""

import os
import json
import asyncio
import logging
import re
from typing import Optional, Any

logger = logging.getLogger("auto_apply.form_filler")

# Common question patterns and smart default answers
_NOTICE_PATTERNS = re.compile(r"notice period|joining period|available.*from|start date", re.I)
_SALARY_PATTERNS = re.compile(r"expected salary|ctc|compensation|salary expectation|lpa|lakh", re.I)
_EXPERIENCE_PATTERNS = re.compile(r"years? of experience|total experience|work exp", re.I)
_LOCATION_PATTERNS = re.compile(r"current location|city|relocat", re.I)
_COVER_PATTERNS = re.compile(r"cover letter|why.*apply|motivation|tell us|about yourself", re.I)


class AIAnswerGenerator:
    """
    Uses LangChain + Gemini/Claude to generate contextual, professional
    answers to custom job application questions.
    """

    def __init__(self, user_profile: dict):
        self.user = user_profile
        self._llm = None

    def _get_llm(self):
        """Lazy-load the LLM (Gemini preferred, Claude fallback)."""
        if self._llm:
            return self._llm
        gemini_key = os.getenv("GEMINI_API_KEY")
        anthropic_key = os.getenv("ANTHROPIC_API_KEY")
        if gemini_key:
            try:
                from langchain_google_genai import ChatGoogleGenerativeAI
                self._llm = ChatGoogleGenerativeAI(
                    model="gemini-2.0-flash",
                    google_api_key=gemini_key,
                    temperature=0.3,
                )
                return self._llm
            except Exception:
                pass
        if anthropic_key:
            try:
                from langchain_anthropic import ChatAnthropic
                self._llm = ChatAnthropic(model="claude-sonnet-4-5", temperature=0.3)
                return self._llm
            except Exception:
                pass
        return None

    def answer_question(self, question: str, job_context: dict = None) -> str:
        """
        Generate a professional, contextual answer for a custom job question.
        Falls back to rule-based answers if LLM unavailable.
        """
        # Fast rule-based answers for common patterns
        rule_answer = self._rule_based_answer(question, job_context)
        if rule_answer:
            return rule_answer

        # LLM-powered answer
        llm = self._get_llm()
        if not llm:
            return self._fallback_answer(question)

        try:
            skills_str = ", ".join(self.user.get("skills", []))
            prompt = f"""You are a professional job applicant answering a job application question.

Candidate Profile:
- Name: {self.user.get('name', 'Candidate')}
- Role Target: {self.user.get('target_role', 'Software Engineer')}
- Skills: {skills_str}
- Experience: {self.user.get('experience', 2)} years
- Location: {self.user.get('location', 'India')}

Job Applied For: {job_context.get('title', 'Software Engineer') if job_context else 'Software Engineer'}
Company: {job_context.get('company', 'the company') if job_context else 'the company'}

Application Question: "{question}"

Write a professional, concise, specific answer (2-4 sentences max) that:
- Highlights relevant skills and experience
- Is authentic and personalized
- Avoids generic phrases
- Is appropriate for a formal job application

Answer:"""
            response = llm.invoke(prompt)
            return response.content.strip()
        except Exception as e:
            logger.warning(f"[AIAnswerGenerator] LLM failed: {e}. Using fallback.")
            return self._fallback_answer(question)

    def _rule_based_answer(self, question: str, job_context: dict = None) -> Optional[str]:
        """Return a smart rule-based answer for common question types."""
        if _NOTICE_PATTERNS.search(question):
            return "I am available to join within 30 days of receiving an offer."
        if _SALARY_PATTERNS.search(question):
            exp = self.user.get("experience", 2)
            base = max(4, int(exp * 2.5))
            return f"{base} LPA (open to negotiation based on total compensation)"
        if _EXPERIENCE_PATTERNS.search(question):
            exp = self.user.get("experience", 2)
            return f"{exp} years"
        if _LOCATION_PATTERNS.search(question):
            return self.user.get("location", "Mumbai, India")
        return None

    def _fallback_answer(self, question: str) -> str:
        """Generic fallback when LLM is not available."""
        if "salary" in question.lower():
            return "Open to discussion based on the role and responsibilities."
        if "relocat" in question.lower():
            return "Yes, I am open to relocation for the right opportunity."
        if "why" in question.lower():
            return "I am excited about this opportunity and believe my skills align well with the role requirements."
        return "I am enthusiastic about this position and look forward to contributing to the team."

    def generate_cover_letter(self, job: dict) -> str:
        """Generate a tailored cover letter for a job application."""
        llm = self._get_llm()
        skills_str = ", ".join(self.user.get("skills", [])[:8])
        name = self.user.get("name", "Candidate")

        if not llm:
            return (
                f"Dear Hiring Manager,\n\n"
                f"I am {name}, an experienced {self.user.get('target_role', 'professional')} "
                f"with {self.user.get('experience', 2)} years of experience in {skills_str}. "
                f"I am excited to apply for the {job.get('title', 'position')} role at {job.get('company', 'your company')}.\n\n"
                f"My background closely aligns with the requirements of this role, and I am confident "
                f"I can contribute significantly to your team.\n\n"
                f"Best regards,\n{name}"
            )

        try:
            prompt = f"""Write a professional, personalized cover letter for:

Applicant: {name}
Target Role: {job.get('title', 'Software Engineer')}
Company: {job.get('company', 'Company')}
Applicant Skills: {skills_str}
Applicant Experience: {self.user.get('experience', 2)} years
Job Description: {str(job.get('description', ''))[:500]}

Requirements:
- 3 short paragraphs
- Specific skill mentions
- Professional and enthusiastic tone
- Under 250 words
- No generic filler phrases"""
            response = llm.invoke(prompt)
            return response.content.strip()
        except Exception as e:
            logger.warning(f"[AIAnswerGenerator] Cover letter LLM failed: {e}")
            return self._fallback_answer("cover letter")


class FormFiller:
    """
    Scans page DOM for form fields, detects their context,
    and fills them intelligently using AIAnswerGenerator.
    """

    def __init__(self, browser_manager, user_profile: dict):
        self.bm = browser_manager
        self.ai = AIAnswerGenerator(user_profile)
        self.user = user_profile

    async def fill_form(self, page, job: dict, resume_path: str = None) -> bool:
        """
        Auto-detect and fill all form fields on the current page.
        Returns True if form appears successfully filled.
        """
        logger.info(f"[FormFiller] Scanning form on: {page.url}")
        filled_count = 0
        errors = []

        # Text inputs and textareas
        try:
            inputs = await page.locator("input[type='text'], input[type='tel'], textarea").all()
            for inp in inputs:
                try:
                    label = await self._get_label(page, inp)
                    if not label:
                        continue
                    answer = self.ai.answer_question(label, job)
                    await inp.fill(answer)
                    filled_count += 1
                    await asyncio.sleep(0.3)
                except Exception as e:
                    errors.append(str(e))
        except Exception as e:
            logger.warning(f"[FormFiller] Text input scan failed: {e}")

        # Select dropdowns
        try:
            selects = await page.locator("select").all()
            for sel in selects:
                try:
                    label = await self._get_label(page, sel)
                    if not label:
                        continue
                    options = await sel.locator("option").all_text_contents()
                    if not options:
                        continue
                    # Pick the most suitable option
                    best = self._pick_option(label, options)
                    await sel.select_option(label=best)
                    filled_count += 1
                except Exception as e:
                    errors.append(str(e))
        except Exception as e:
            logger.warning(f"[FormFiller] Select scan failed: {e}")

        # Radio buttons
        try:
            radios = await page.locator("input[type='radio']").all()
            grouped_radios = {}
            for r in radios:
                name = await r.get_attribute("name")
                if not name: continue
                if name not in grouped_radios:
                    grouped_radios[name] = []
                grouped_radios[name].append(r)
                
            for name, r_list in grouped_radios.items():
                try:
                    fieldset = page.locator(f"input[type='radio'][name='{name}']").locator("xpath=ancestor::fieldset").first
                    q_label = ""
                    if await fieldset.count() > 0 and await fieldset.locator("legend").count() > 0:
                        q_label = await fieldset.locator("legend").first.inner_text()
                    else:
                        q_label = name.replace("_", " ")
                        
                    options = []
                    for r in r_list:
                        val = await r.get_attribute("value") or ""
                        el_id = await r.get_attribute("id")
                        if el_id:
                            lbl = page.locator(f"label[for='{el_id}']")
                            if await lbl.count() > 0:
                                val = await lbl.first.inner_text()
                        options.append(val.strip())
                        
                    best = self._pick_option(q_label, options)
                    if best:
                        for i, opt in enumerate(options):
                            if opt == best:
                                await r_list[i].check(force=True)
                                filled_count += 1
                                break
                except Exception as e:
                    errors.append(str(e))
        except Exception as e:
            logger.warning(f"[FormFiller] Radio scan failed: {e}")

        # File upload (resume)
        if resume_path:
            try:
                file_inputs = await page.locator("input[type='file']").all()
                for fi in file_inputs:
                    try:
                        await fi.set_input_files(resume_path)
                        logger.info(f"[FormFiller] Uploaded resume: {resume_path}")
                        filled_count += 1
                        await asyncio.sleep(1.0)
                    except Exception as e:
                        errors.append(f"file_upload: {e}")
            except Exception as e:
                logger.warning(f"[FormFiller] File input scan failed: {e}")

        logger.info(f"[FormFiller] Filled {filled_count} fields. Errors: {len(errors)}")
        return filled_count > 0

    async def _get_label(self, page, element) -> str:
        """Try to find a descriptive label for a form element."""
        try:
            # Try aria-label
            aria = await element.get_attribute("aria-label") or ""
            if aria.strip():
                return aria.strip()
            # Try placeholder
            placeholder = await element.get_attribute("placeholder") or ""
            if placeholder.strip():
                return placeholder.strip()
            # Try associated <label>
            el_id = await element.get_attribute("id") or ""
            if el_id:
                label_el = page.locator(f"label[for='{el_id}']")
                if await label_el.count() > 0:
                    return (await label_el.first.inner_text()).strip()
            # Try name attribute
            name = await element.get_attribute("name") or ""
            return name.replace("_", " ").replace("-", " ").strip()
        except Exception:
            return ""

    def _pick_option(self, label: str, options: list[str]) -> str:
        """Pick the most appropriate dropdown option based on label context."""
        label_lower = label.lower()
        if "notice" in label_lower or "period" in label_lower:
            for opt in options:
                if "30" in opt or "one month" in opt.lower() or "1 month" in opt.lower():
                    return opt
        if "experience" in label_lower or "year" in label_lower:
            exp = self.user.get("experience", 2)
            for opt in options:
                digits = re.findall(r'\d+', opt)
                if digits and abs(int(digits[0]) - exp) <= 1:
                    return opt
        if "gender" in label_lower:
            return next((o for o in options if "prefer not" in o.lower() or "male" in o.lower()), options[0])
        # Default: pick first non-empty, non-placeholder option
        for opt in options:
            if opt and not any(x in opt.lower() for x in ["select", "choose", "please"]):
                return opt
        return options[0] if options else ""
