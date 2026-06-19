# Project Files Explanation (5-Minute Read)

## 🤖 AI AGENTS & WORKFLOW ARCHITECTURE

### What is MCP (Model Context Protocol)?

**MCP** is like a **remote control for your browser**. Instead of you clicking buttons manually, MCP lets the computer control the browser automatically.

**How MCP Works:**
```
Your App (app.py) → Sends Command → MCP Server (mcp_server.py) → Controls Browser → Returns Result
```

**Example Flow:**
1. You click "Search Jobs" in the app
2. App sends message to MCP: "Search for Python Developer in Chennai"
3. MCP opens Chrome, goes to LinkedIn, types in search box, clicks search
4. MCP reads job results from the page
5. MCP sends job list back to the app
6. You see the jobs on your screen

**Why Use MCP?**
- Separates browser automation from main app
- Can run on different computers (scalable)
- Handles browser crashes without crashing the app
- Multiple apps can use the same MCP server

---

### 🧠 AI AGENTS IN THIS PROJECT

We have **2 Main AI Agents** that work together:

#### **1. ExpertAgent** (The Smart Advisor)
**Location:** `agents.py` - ExpertAgent class

**What it does:**
- Reads job descriptions and explains them in simple words
- Extracts skills from your resume (Python, Java, etc.)
- Figures out what job role you're looking for
- Improves your resume to pass ATS (Applicant Tracking Systems)
- Checks if a job matches your profile

**Methods (Functions):**
1. **explain_job()** - Explains what a job is about
   - Input: Job title + description
   - Output: Simple bullet points (tasks, skills needed, good for fresher?)
   - Uses: OpenAI GPT-3.5

2. **extract_skills()** - Finds technical skills in your resume
   - Input: Resume text
   - Output: "Python, JavaScript, SQL, Docker, AWS"
   - Uses: OpenAI GPT-3.5

3. **extract_job_role()** - Identifies your target job
   - Input: Resume text
   - Output: "Python Developer" or "QA Engineer"
   - Uses: OpenAI GPT-3.5

4. **improve_resume()** - Makes your resume better
   - Input: Resume text + what to improve
   - Output: JSON with improved summary, skills, action items, ATS tips
   - Uses: OpenAI GPT-3.5 with JSON mode

5. **check_job_relevance()** - Checks if job matches your role
   - Input: Job title + your role
   - Output: True/False
   - Logic: Simple keyword matching

**Example Usage:**
```python
expert = ExpertAgent()
explanation = expert.explain_job("Python Developer", "Build web apps...")
# Returns: "• Main task: Develop web applications using Python..."
```

---

#### **2. JobScoutAgent** (The Job Analyzer)
**Location:** `agents.py` - JobScoutAgent class

**What it does:**
- Analyzes job type (Easy Apply, WhatsApp, External)
- Decides how to apply (automatic or manual)
- Checks if your resume has all required information

**Methods (Functions):**
1. **analyze_job_type()** - Identifies job application method
   - Input: Job link + description
   - Output: ("AUTO_EASY", "message") or ("MANUAL_WHATSAPP", "message")
   - Logic: Looks for keywords like "easy apply", "whatsapp"

2. **check_resume_fields()** - Finds missing info in resume
   - Input: Resume text
   - Output: List of missing items ["Email address", "Phone number"]
   - Logic: Checks for @, numbers, keywords like "experience"

**Example Usage:**
```python
scout = JobScoutAgent()
job_type, message = scout.analyze_job_type(job_link, description)
if job_type == "AUTO_EASY":
    # Apply automatically
```

---

### 🔄 WORKFLOW: How Agents Work Together

**Scenario: User Searches for Jobs**

```
┌─────────────────────────────────────────────────────────────┐
│ STEP 1: User Action                                         │
│ User clicks "Search Jobs" → Enters "Python Developer"       │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ STEP 2: App → MCP Client                                    │
│ app.py calls: mcp.search_jobs_combined("Python", "Chennai") │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ STEP 3: MCP Client → MCP Server                             │
│ mcp_client.py sends HTTP request to localhost:8765          │
│ POST /search_jobs {"query": "Python", "location": "Chennai"}│
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ STEP 4: MCP Server → Browser Automation                     │
│ mcp_server.py:                                              │
│ 1. Opens Chrome with Playwright                             │
│ 2. Goes to LinkedIn jobs page                               │
│ 3. Types "Python Developer" in search box                   │
│ 4. Types "Chennai" in location box                          │
│ 5. Clicks search button                                     │
│ 6. Waits for results to load                                │
│ 7. Reads job cards (title, company, link, description)      │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ STEP 5: MCP Server → MCP Client                             │
│ Returns: {"jobs": [{"title": "...", "company": "..."}]}    │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ STEP 6: App → ExpertAgent                                   │
│ For each job:                                               │
│ - expert.check_job_relevance(job_title, user_role)         │
│ - Shows ✅ if matches, ⚠️ if doesn't match                  │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ STEP 7: Display to User                                     │
│ Shows 3 jobs with "Explain" and "Apply" buttons             │
└─────────────────────────────────────────────────────────────┘
```

---

**Scenario: User Clicks "Explain Job"**

```
┌─────────────────────────────────────────────────────────────┐
│ User clicks "Explain" button on a job                       │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ App calls: expert.explain_job(title, description)           │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ ExpertAgent → OpenAI API                                    │
│ Sends prompt: "Explain this job simply..."                  │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ OpenAI returns explanation in bullet points                 │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ App displays explanation to user                            │
└─────────────────────────────────────────────────────────────┘
```

---

**Scenario: User Clicks "Auto Apply"**

```
┌─────────────────────────────────────────────────────────────┐
│ User clicks "Auto Apply" button                             │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ JobScoutAgent checks resume                                 │
│ scout.check_resume_fields(resume_text)                      │
│ Returns: ["Phone number"] (if missing)                      │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ If resume OK → App → MCP Client                             │
│ mcp.apply_job(job_link, user_data)                          │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ MCP Server → Browser Automation                             │
│ 1. Opens job page                                           │
│ 2. Clicks "Easy Apply" button                               │
│ 3. Detects form fields (phone, email, name)                 │
│ 4. Fills in user data automatically                         │
│ 5. Clicks "Next" or "Submit"                                │
│ 6. Returns status: "applied" or "needs_review"              │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ App saves to database                                       │
│ db.save_applied_job(user_id, job_title, company, link)     │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│ Shows success message to user                               │
└─────────────────────────────────────────────────────────────┘
```

---

### 🔧 MCP TOOLS (Available Commands)

The MCP Server provides these tools:

1. **check_login** - Checks if logged into LinkedIn
2. **search_jobs** - Searches for jobs on LinkedIn
3. **apply_job** - Applies to a job automatically
4. **goto_url** - Opens any URL in browser
5. **close_browser** - Closes the browser

**How to call a tool:**
```python
# From app.py
import mcp_client as mcp

# Check login
result = mcp.check_login("chrome")
if result["logged_in"]:
    print("Logged in!")

# Search jobs
jobs = mcp.search_jobs_combined("Python", "Chennai", "linkedin", "chrome")
print(f"Found {len(jobs['jobs'])} jobs")

# Apply to job
result = mcp.apply_job(job_link, {"email": "user@example.com", "phone": "1234567890"}, "chrome")
print(result["message"])
```

---

### 📊 AGENT DECISION TREE

```
User uploads resume
        ↓
[ExpertAgent.extract_skills()]
        ↓
Skills saved: "Python, SQL, Docker"
        ↓
[ExpertAgent.extract_job_role()]
        ↓
Role identified: "Python Developer"
        ↓
User searches for jobs
        ↓
[MCP searches LinkedIn]
        ↓
Returns 3 jobs
        ↓
For each job:
    ↓
    [ExpertAgent.check_job_relevance()]
    ↓
    If matches → Show ✅
    If doesn't match → Show ⚠️
        ↓
    User clicks "Explain"
        ↓
        [ExpertAgent.explain_job()]
        ↓
        Shows AI explanation
            ↓
    User clicks "Auto Apply"
        ↓
        [JobScoutAgent.check_resume_fields()]
        ↓
        If missing fields → Show warning
        If complete → Continue
            ↓
            [JobScoutAgent.analyze_job_type()]
            ↓
            If "AUTO_EASY" → [MCP.apply_job()]
            If "MANUAL" → Show manual instructions
                ↓
                [MCP fills form automatically]
                ↓
                Returns: "applied" or "needs_review"
                    ↓
                    [Database saves application]
                    ↓
                    User sees success message
```

---

### 🎯 KEY DIFFERENCES: Agents vs MCP

| Feature | AI Agents | MCP Server |
|---------|-----------|------------|
| **Purpose** | Think and analyze | Do physical actions |
| **Technology** | OpenAI GPT-3.5 | Playwright browser automation |
| **Input** | Text (job descriptions, resumes) | Commands (search, click, type) |
| **Output** | Text (explanations, suggestions) | Actions (opens pages, fills forms) |
| **Speed** | 2-5 seconds (API call) | 5-10 seconds (browser actions) |
| **Cost** | Uses OpenAI credits | Free (just CPU) |
| **Example** | "This job needs Python skills" | Clicks "Apply" button on LinkedIn |

---

### 🚀 LANGGRAPH WORKFLOW (Future Enhancement)

**Note:** This project doesn't currently use LangGraph, but here's how it COULD work:

**LangGraph** is a framework for building multi-agent workflows where agents make decisions and call each other.

**Potential LangGraph Workflow:**

```python
from langgraph.graph import StateGraph

# Define workflow
workflow = StateGraph()

# Add nodes (agents)
workflow.add_node("resume_analyzer", ExpertAgent.extract_skills)
workflow.add_node("job_searcher", mcp.search_jobs)
workflow.add_node("job_matcher", ExpertAgent.check_job_relevance)
workflow.add_node("job_applier", mcp.apply_job)

# Define edges (flow)
workflow.add_edge("resume_analyzer", "job_searcher")
workflow.add_edge("job_searcher", "job_matcher")
workflow.add_conditional_edge(
    "job_matcher",
    lambda x: "apply" if x["match"] else "skip",
    {"apply": "job_applier", "skip": "end"}
)

# Run workflow
result = workflow.run({"resume": resume_text, "query": "Python Developer"})
```

**Benefits of LangGraph:**
- Agents can make decisions automatically
- Complex workflows with branching logic
- Retry failed steps automatically
- Parallel execution of multiple agents
- Better error handling

---

## Main Application Files

### 1. **app.py** (Main Application)
- This is the main file that runs your job application website
- Shows login/register pages
- Lets users search for jobs on LinkedIn
- Allows users to apply to jobs automatically
- Manages user profiles and resumes
- Run with: `streamlit run app.py`

### 2. **database.py** (Database Manager)
- Stores all user information (name, email, password)
- Saves job applications you've made
- Keeps track of your resume and skills
- Uses PostgreSQL database to remember everything
- Handles login verification (checks if password is correct)

### 3. **mcp_server.py** (Browser Automation Server)
- Controls the Chrome browser automatically
- Opens LinkedIn and searches for jobs
- Fills out job application forms for you
- Clicks buttons and types information automatically
- Must run BEFORE starting the app: `python mcp_server.py`

### 4. **mcp_client.py** (Communication Bridge)
- Connects app.py to mcp_server.py
- Sends commands like "search for jobs" or "apply to this job"
- Gets results back from the browser automation
- Works like a messenger between the app and browser

### 5. **agents.py** (AI Helper)
- Uses OpenAI to understand job descriptions
- Extracts skills from your resume
- Explains what a job is about in simple words
- Checks if a job matches your profile
- Gives suggestions to improve your resume

## Configuration Files

### 6. **.env** (Secret Settings)
- Stores your database password
- Keeps your OpenAI API key safe
- Contains sensitive information (never share this file!)
- Format: `DATABASE_URL=your_database_link`

### 7. **requirements.txt** (Required Software List)
- Lists all Python packages needed to run the app
- Install everything with: `pip install -r requirements.txt`
- Includes: streamlit, playwright, openai, sqlalchemy, etc.

### 8. **README.md** (Project Instructions)
- Explains what the project does
- Shows how to install and run the application
- Lists features like job search and auto-apply
- Contains Docker setup instructions

## Utility Files

### 9. **reset_db.py** (Database Cleaner)
- Deletes all users and job data from database
- Useful when you want to start fresh
- Run with: `python reset_db.py`
- WARNING: This deletes everything!

### 10. **login_automation_profile.py** (LinkedIn Login Helper)
- Helps you login to LinkedIn once
- Saves your login session in AutomationProfile folder
- You only need to login manually once
- After that, the bot remembers you

## Data Storage

### 11. **jobapp.db** (SQLite Database File)
- Alternative to PostgreSQL (simpler, local storage)
- Stores users and job applications
- Created automatically when you run the app
- Can be deleted to reset everything

### 12. **AutomationProfile/** (Browser Data Folder)
- Stores your LinkedIn login session
- Keeps cookies and browser settings
- Prevents you from logging in every time
- Like a separate Chrome profile just for the bot

## How Everything Works Together:

1. **Start mcp_server.py** → Opens browser automation server
2. **Run app.py** → Opens the website in your browser
3. **Register/Login** → database.py saves your info
4. **Search Jobs** → app.py asks mcp_client.py → mcp_server.py searches LinkedIn
5. **Apply to Job** → mcp_server.py fills the form automatically
6. **AI Analysis** → agents.py explains the job using OpenAI

## Quick Start Commands:

```bash
# Install everything
pip install -r requirements.txt

# Start automation server (Terminal 1)
python mcp_server.py

# Start web app (Terminal 2)
streamlit run app.py

# Reset database if needed
python reset_db.py
```

## Important Notes:

- **mcp_server.py MUST run first** before starting the app
- **AutomationProfile** folder keeps you logged into LinkedIn
- **.env** file contains passwords - keep it secret!
- **database.py** handles all data storage
- **agents.py** needs OpenAI API key to work
- **Port 8765** is used by mcp_server.py
- **Port 8501** is used by Streamlit app

## File Dependencies:

```
app.py
  ├── database.py (stores data)
  ├── mcp_client.py (talks to browser)
  └── agents.py (AI features)

mcp_client.py
  └── mcp_server.py (controls browser)

mcp_server.py
  └── AutomationProfile/ (saves login)

database.py
  └── jobapp.db or PostgreSQL (stores everything)
```

## Troubleshooting:

- **"MCP Server offline"** → Run `python mcp_server.py` first
- **"Login failed"** → Run `python reset_db.py` and create new account
- **"Module not found"** → Run `pip install -r requirements.txt`
- **"Database error"** → Check .env file has correct DATABASE_URL
- **"LinkedIn not opening"** → Check AutomationProfile folder exists

---

**Total Reading Time: ~5 minutes**
