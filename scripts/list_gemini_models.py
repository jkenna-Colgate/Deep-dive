"""List the Gemini models your API key can access.

Your key may grant a different set of models than someone else's. Run this once
after setting GEMINI_API_KEY (in .env or the environment) to see what's available,
then set LLM_MODEL in .env to the id you want (blank uses the provider default).

    python scripts/list_gemini_models.py
"""

import os

from dotenv import load_dotenv


def main() -> None:
    load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise SystemExit("Set GEMINI_API_KEY (in .env or the environment) first.")

    from google import genai

    client = genai.Client(api_key=api_key)
    print("Gemini models available to this key (support generateContent):\n")
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if not actions or "generateContent" in actions:
            label = getattr(m, "display_name", "") or ""
            print(f"  {m.name}  {('— ' + label) if label else ''}")


if __name__ == "__main__":
    main()
