# 🤖 AI Smart Job Application Agent

An end-to-end agentic AI system that searches jobs, matches them to your skills using NLP, ranks them, and automates recruiter outreach and interview scheduling.

---

## 📁 Folder Structure

```
ai_job_agent/
├── app.py                        ← Streamlit dashboard (main entry point)
├── requirements.txt              ← All Python dependencies
├── .env.example                  ← Environment variable template
├── data/                         ← SQLite database (auto-created)
│   └── jobs.db
│
├── agents/
│   ├── __init__.py
│   └── job_agent.py              ← LangChain ReAct agent with Claude LLM
│
├── database/
│   ├── __init__.py
│   └── db.py                     ← All SQLite CRUD operations
│
├── scrapers/
│   ├── __init__.py
│   └── job_scraper.py            ← RemoteOK + Arbeitnow API scrapers
│
├── nlp/
│   ├── __init__.py
│   └── matcher.py                ← TF-IDF + skill intersection matching
│
├── scheduler/
│   ├── __init__.py
│   └── meeting_scheduler.py      ← Email drafting + interview scheduling
│
└── utils/
    ├── __init__.py
    └── helpers.py                ← Shared utilities (formatting, parsing)
```

---

## 🚀 Quick Start

### 1. Clone / download the project
```bash
cd ai_job_agent
```

### 2. Create a virtual environment
```bash
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Set up environment variables
```bash
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY
```

### 5. Run the app
```bash
streamlit run app.py
```

---

## 🔑 Features

| Feature | Description |
|---|---|
| 🔍 Job Scraping | Fetches live jobs from RemoteOK & Arbeitnow (no key needed) |
| 🧮 NLP Matching | TF-IDF cosine similarity + exact skill intersection scoring |
| 🏆 Job Ranking | Ranks all jobs 0–100% match with matched/missing skills |
| 🤖 AI Agent | LangChain ReAct agent with Claude as the reasoning engine |
| 📧 Outreach | Drafts personalised recruiter emails automatically |
| 📅 Scheduling | Checks availability and schedules mock interview meetings |
| 💾 Persistence | SQLite database stores users, jobs, matches, and meetings |
| 📊 Dashboard | Plotly charts: match scores, skill gaps, interview timeline |

---

## 🛠️ Tech Stack

- **Frontend**: Streamlit
- **AI Agent**: LangChain (ReAct pattern) + Anthropic Claude
- **NLP**: scikit-learn TF-IDF
- **Scraping**: Requests + BeautifulSoup + public APIs
- **Database**: SQLite (via Python `sqlite3`)
- **Charts**: Plotly Express

---

## 💡 How It Works

```
User Profile (skills, role, location)
        ↓
[AI Agent] ─── Tool 1: search_jobs ──────→ Scrape RemoteOK + Arbeitnow
                                                   ↓ Store in SQLite
        └──── Tool 2: match_and_rank ─────→ TF-IDF NLP matching
                                                   ↓ Score 0–100%
        └──── Tool 3: compose_outreach ───→ Draft recruiter email
        └──── Tool 4: schedule_meeting ───→ Check availability + book slot
                                                   ↓
                          Dashboard (Streamlit) shows ranked results
```

---

## ⚙️ Configuration

### Using Without API Key (Recommended for Beginners)
Turn off the **"Use LangChain AI Agent"** toggle in the app. This runs a fast direct pipeline (scrape → NLP match → rank) without needing any API key.

### Using With Claude API Key
1. Get a free API key at https://console.anthropic.com
2. Enter it in the sidebar or add it to `.env`
3. Enable the **"Use LangChain AI Agent"** toggle

### Email (Optional)
Add your Gmail SMTP credentials to `.env` to send real outreach emails. Without them, the app simulates email sending.

---

## 📦 Dependencies Explained

| Package | Why |
|---|---|
| `streamlit` | UI dashboard |
| `langchain` | Agent framework |
| `langchain-anthropic` | Claude LLM integration |
| `scikit-learn` | TF-IDF vectorizer |
| `requests` + `beautifulsoup4` | HTTP + HTML parsing |
| `plotly` | Interactive charts |
| `fake-useragent` | Rotate browser headers |
| `python-dotenv` | Load .env file |

---

## 🐛 Troubleshooting

**"No jobs found"** → Try a broader role like "Developer" or "Engineer"

**Agent timeout** → Reduce `max_iterations` in `agents/job_agent.py` line ~100

**SQLite errors** → Delete `data/jobs.db` and restart the app

**Import errors** → Make sure you're in the `ai_job_agent/` folder when running
