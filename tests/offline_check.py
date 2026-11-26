"""
tests/offline_check.py - after an offline install, check that ClipAsk is set
to offline mode and that the real Ollama on this machine answers a question.
GitHub Actions runs this (see .github/workflows/windows.yml).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.expanduser("~"), ".clipask"))

import ai_client  # noqa: E402
import settings  # noqa: E402
import typist  # noqa: E402

current = settings.load_settings()
print("provider:", current.provider, "| model:", current.model)
assert current.provider == "ollama", current.provider
answer = ai_client.ask("ollama", current.model, "", "Write a C program that prints hello.", current.system_prompt)
print(typist.prepare_text(answer))
assert "printf" in answer or "puts" in answer, answer
print("OFFLINE AI ANSWERED")
