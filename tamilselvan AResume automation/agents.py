import os
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# Fix: use OpenAI v1 client style (not old openai.api_key = ... approach)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


class ExpertAgent:
    """Explains job descriptions and extracts skills from resume."""

    def explain_job(self, job_title: str, description: str) -> str:
        if not description or len(description) < 10:
            return "No detailed description available for this job."

        prompt = f"""
Explain this job role simply for a job candidate.
Job Title: {job_title}
Description: {description}

Respond in English with 3-4 bullet points covering:
- What is the main task?
- What skills are needed?
- Is it a good opportunity?
- Is it suitable for a fresher or experienced person?
"""
        try:
            response = client.chat.completions.create(
                model    = "gpt-3.5-turbo",
                messages = [{"role": "user", "content": prompt}]
            )
            return response.choices[0].message.content
        except Exception as e:
            return f"AI Error: {str(e)}"

    def extract_skills(self, text: str) -> str:
        """Extract technical skills from resume text."""
        if not text or len(text) < 50:
            return "No skills found in resume."

        prompt = f"""
Extract only professional technical skills and programming languages from this resume.
Return ONLY a comma-separated list. No explanations, no extra text.

Resume:
{text[:3000]}
"""
        try:
            response = client.chat.completions.create(
                model       = "gpt-3.5-turbo",
                messages    = [{"role": "user", "content": prompt}],
                temperature = 0.3
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"Error extracting skills: {str(e)}"

    def extract_job_role(self, text: str) -> str:
        """Extract the primary job role/title from resume."""
        if not text or len(text) < 50:
            return "Software Developer"

        prompt = f"""
From this resume text, extract the person's PRIMARY job role or target job title.
Return ONLY the job title — nothing else. Example: "Python Developer" or "QA Engineer".

Resume:
{text[:2000]}
"""
        try:
            response = client.chat.completions.create(
                model       = "gpt-3.5-turbo",
                messages    = [{"role": "user", "content": prompt}],
                temperature = 0.1
            )
            return response.choices[0].message.content.strip()
        except Exception:
            return "Software Developer"

    def improve_resume(self, resume_text: str, instruction: str = "") -> dict:
        """AI improves resume and returns actionable suggestions."""
        prompt = f"""
You are an expert resume writer and ATS specialist.
{f'User instruction: {instruction}' if instruction else ''}

Analyze this resume and provide improvements to score above 80% ATS:

Resume:
{resume_text[:3000]}

Return ONLY valid JSON:
{{
  "improved_summary": "rewritten professional summary",
  "improved_skills": "comprehensive skills list",
  "action_items": ["specific thing to add 1", "specific thing to add 2", "specific thing to add 3"],
  "ats_tips": ["tip 1", "tip 2", "tip 3"],
  "score_estimate": 0
}}
"""
        try:
            import json
            response = client.chat.completions.create(
                model                = "gpt-3.5-turbo",
                messages             = [{"role": "user", "content": prompt}],
                response_format      = {"type": "json_object"}
            )
            return json.loads(response.choices[0].message.content)
        except Exception as e:
            return {
                "improved_summary": "",
                "improved_skills":  "",
                "action_items":     [f"Error: {str(e)}"],
                "ats_tips":         [],
                "score_estimate":   0
            }

    def check_job_relevance(self, job_title: str, user_role: str) -> bool:
        """Check if a job is relevant to the user's profile role."""
        if not user_role:
            return True
        role_words = user_role.lower().split()
        job_lower  = job_title.lower()
        return any(word in job_lower for word in role_words)


class JobScoutAgent:
    """Analyzes job type and decides apply method."""

    def __init__(self, linkedin_agent=None):
        self.linkedin = linkedin_agent

    def analyze_job_type(self, job_link: str, description: str) -> tuple:
        desc_lower = description.lower()

        if "whatsapp" in desc_lower or "wa.me" in job_link.lower():
            return "MANUAL_WHATSAPP", "⚠️ This job requires applying via WhatsApp. I will guide you through it."

        if "easy apply" in desc_lower or "easy-apply" in desc_lower:
            return "AUTO_EASY", "✅ This is an Easy Apply job — I can apply automatically!"

        return "EXTERNAL", "🔗 This job requires applying on an external site."

    def check_resume_fields(self, resume_text: str) -> list:
        """Return list of missing fields in resume."""
        missing = []
        text = resume_text.lower()
        if "@" not in text:
            missing.append("Email address")
        if not any(char.isdigit() for char in text):
            missing.append("Phone number")
        if "experience" not in text and "worked" not in text:
            missing.append("Work experience section")
        if "education" not in text and "degree" not in text:
            missing.append("Education section")
        return missing
