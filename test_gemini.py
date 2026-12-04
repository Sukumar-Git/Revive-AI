"""Quick check: does your Gemini key and model work?
Run in the project folder:   python test_gemini.py
"""
import os

from dotenv import load_dotenv

load_dotenv()
key = os.getenv("GEMINI_API_KEY", "").strip()
configured = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()

print("Key found:", bool(key), "| length:", len(key), "| starts with:", key[:4] if key else "-")
if not key:
    raise SystemExit("No GEMINI_API_KEY in your .env file.")

from google import genai

client = genai.Client(api_key=key)
models = [configured] + [m for m in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-2.5-flash") if m != configured]

for m in models:
    try:
        r = client.models.generate_content(model=m, contents="Reply with the single word: OK")
        print(f"[WORKS]  {m} -> {r.text.strip()}")
    except Exception as e:
        print(f"[FAILED] {m} -> {type(e).__name__}: {str(e)[:300]}")
