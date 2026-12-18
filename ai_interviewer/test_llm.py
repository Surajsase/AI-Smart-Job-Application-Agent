import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(r"E:\ai_job_agent\.env"))

key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
print(f"Key found: {bool(key)}")
print(f"Key length: {len(key) if key else 0}")
print(f"Key prefix: {key[:10] if key else 'NONE'}...")

if key:
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        for model in ["gemini-1.5-flash", "gemini-2.0-flash", "gemini-1.5-flash-latest"]:
            try:
                llm = ChatGoogleGenerativeAI(model=model, temperature=0.7, google_api_key=key)
                resp = llm.invoke("Say hello in one sentence.")
                print(f"Model {model} works! Response: {resp.content[:80]}")
                break
            except Exception as e:
                print(f"Model {model} failed: {type(e).__name__}: {e}")
    except ImportError as e:
        print(f"Import error: {e}")
else:
    print("NO API KEY FOUND!")
