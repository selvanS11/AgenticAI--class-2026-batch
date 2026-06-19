import os
import re
from pathlib import Path


def _extract_openai_key(text: str) -> str | None:
    # Supports:
    # OPENAI_API_KEY ="sk-..."
    # OPENAI_API_KEY='sk-...'
    # OPENAI_API_KEY=sk-...
    patterns = [
        r"OPENAI_API_KEY\s*=\s*\"([^\"]+)\"",
        r"OPENAI_API_KEY\s*=\s*'([^']+)'",
        r"OPENAI_API_KEY\s*=\s*([^\s\r\n]+)",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    return None


def main() -> None:
    # Default to the user-provided file path from the task attachments.
    default_key_file = r"C:\Users\visionaid50\Documents\Custom Office Templates\openAI api key.txt"
    key_file = Path(os.environ.get("OPENAI_KEY_FILE", default_key_file))

    if not key_file.exists():
        raise SystemExit(
            f"OpenAI key file not found at: {key_file}. "
            "Set OPENAI_KEY_FILE env var to override."
        )

    key_text = key_file.read_text(encoding="utf-8", errors="ignore")
    key = _extract_openai_key(key_text)
    if not key:
        raise SystemExit(
            "Could not parse OPENAI_API_KEY from the key file. "
            "Expected a line like: OPENAI_API_KEY=\"sk-...\""
        )

    # IMPORTANT: Do not print the key.
    env_path = Path(".env")
    env_path.write_text(f"OPENAI_API_KEY={key}\nPORT=9000\n", encoding="utf-8")

    print(f"Wrote {env_path} (key hidden).")


if __name__ == "__main__":
    main()
