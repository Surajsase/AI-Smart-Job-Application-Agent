#!/usr/bin/env python3
"""
setup.py
─────────
First-time setup script.
Run once with:  python setup.py

What it does:
  1. Creates the data/ directory
  2. Copies .env.example → .env (if .env doesn't exist)
  3. Initialises the SQLite database
  4. Downloads required NLTK data
  5. Prints next steps
"""

import os
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).parent

def step(msg: str):
    print(f"\n{'─'*50}\n✅  {msg}")

def main():
    print("🤖  AI Smart Job Application Agent — Setup")
    print("=" * 50)

    # 1. Create data directory
    (ROOT / "data").mkdir(exist_ok=True)
    step("Created data/ directory")

    # 2. Copy .env.example
    env_example = ROOT / ".env.example"
    env_file    = ROOT / ".env"
    if not env_file.exists() and env_example.exists():
        shutil.copy(env_example, env_file)
        step("Created .env from .env.example — edit it to add your API key")
    else:
        step(".env already exists — skipping")

    # 3. Initialise database
    sys.path.insert(0, str(ROOT))
    try:
        from database.db import init_db
        init_db()
        step("SQLite database initialised at data/jobs.db")
    except Exception as e:
        print(f"⚠️  DB init skipped (install deps first): {e}")

    # 4. NLTK downloads
    try:
        import nltk
        nltk.download("stopwords", quiet=True)
        nltk.download("punkt", quiet=True)
        step("NLTK data downloaded")
    except ImportError:
        print("⚠️  NLTK not installed yet — run pip install -r requirements.txt first")

    # 5. Next steps
    print(f"""
{'='*50}
🎉  Setup complete!

Next steps:
  1.  pip install -r requirements.txt
  2.  Edit .env and add your ANTHROPIC_API_KEY
  3.  streamlit run app.py

The app will open at: http://localhost:8501
{'='*50}
""")

if __name__ == "__main__":
    main()
