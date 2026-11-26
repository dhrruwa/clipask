"""
app.py - the program you start. It works on both Mac and Windows:

    python app.py                 (runs while this window is open)
    python app.py --background    (keeps running after you close the window)
    python app.py --ask-api-key   (saves an API key from here, if none is saved)
    python app.py --use-offline [model]  (switches to the offline AI, Ollama)

Only one ClipAsk runs at a time: starting a new one stops the old one.

What this module does, in simple words:
    It starts the right version for this computer, and little else:

        assistant.py  -> the shared brain: asking the AI, typing, settings
        mac_ui.py     -> the Mac menu-bar item, menu and dialogs
        windows_ui.py -> the Windows tray icon, menu and windows

    Start reading in assistant.py to see how it all works.
"""

import logging
import os
import sys

import ai_client
import settings
import single_copy


def ask_for_api_key_in_terminal():
    """
    `python app.py --ask-api-key` (used by the installers): if this computer
    has no API key saved for the chosen provider, ask for one here and save
    it. getpass hides what you paste, like a password.
    """
    import getpass

    provider = settings.load_settings().provider
    info = ai_client.PROVIDERS[provider]
    if not info.needs_key:
        print(f"{info.label} needs no API key.")
        return
    try:
        if settings.get_api_key(provider):
            print(f"A {info.label} API key is already saved on this computer.")
            return
        print(f"No {info.label} API key is saved on this computer yet. You can create one at {info.key_url}")
        paste_hint = "Paste your key (right-click to paste) and press Enter" if settings.IS_WINDOWS else "Paste your key and press Return"
        try:
            key = getpass.getpass(f"{paste_hint}. It won't be shown; Enter alone skips: ").strip()
        except (EOFError, KeyboardInterrupt):
            key = ""
        if not key:
            print(f"Skipped. You can add it later: ClipAsk menu > API Keys > {info.label}")
            return
        settings.set_api_key(provider, key)
        print(f"Saved in the {settings.KEY_STORE_NAME}.")
    except settings.SettingsError as error:
        print(error)


def use_offline_mode(model=None):
    """`python app.py --use-offline` (used by the installers' offline setup)."""
    current = settings.load_settings()
    current.provider = "ollama"
    if model:
        current.models["ollama"] = model
    settings.save_settings(current)
    print(f"ClipAsk is set to offline mode ({ai_client.PROVIDERS['ollama'].label}, model {current.model}).")


def main():
    if "--background" in sys.argv:
        single_copy.start_in_background()
        return
    if "--ask-api-key" in sys.argv:
        ask_for_api_key_in_terminal()
        return
    if "--use-offline" in sys.argv:
        position = sys.argv.index("--use-offline")
        use_offline_mode(sys.argv[position + 1] if position + 1 < len(sys.argv) else None)
        return

    # Windows' background Python (pythonw.exe) has nowhere to print to, so
    # send its messages and any crash reports to the log file instead.
    if sys.stderr is None:
        os.makedirs(os.path.dirname(settings.LOG_FILE), exist_ok=True)
        sys.stdout = sys.stderr = open(settings.LOG_FILE, "a", buffering=1, encoding="utf-8")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    lock = single_copy.become_the_only_copy()  # keep this variable: it holds the lock

    if settings.IS_WINDOWS:
        import windows_ui as ui
    else:
        import mac_ui as ui
    ui.run()


if __name__ == "__main__":
    main()
