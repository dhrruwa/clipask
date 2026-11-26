"""
assistant.py - the brain of ClipAsk, shared by the Mac and Windows versions.

What this module does, in simple words:
    The menu-bar app (mac_ui.py) and the tray app (windows_ui.py) look
    different but do the same work. All of that shared work lives here:

        hotkey.py    -> notices when you press the shortcut
        clipboard.py -> reads the text you copied
        ai_client.py -> sends it to the AI and gets the answer
        typist.py    -> types the answer into the app you're using
        settings.py  -> remembers your choices and API keys

    Anything you can see (the menu, windows, dialogs) belongs to the "ui"
    object that mac_ui.py or windows_ui.py hands to the Assistant. It has
    these functions:

        run_on_main(function, *args)  run a function on the main thread
        set_status(text)              show status; None means "idle"
        show_popup(text, title, is_error)
        prepare_for_typing()          close the popup, put the focus back
        ask_for_text(...)             a dialog; returns the text or None
        refresh_menu()                update the menu to match the settings
        quit()                        close the app

What happens when you press the shortcut:
    1. hotkey.py notices it (on pynput's background thread).
    2. We hand the work to the main thread, which reads the clipboard,
       checks there's an API key, and shows "Thinking…".
    3. A new background thread asks the AI. This can take several
       seconds, and doing it on the main thread would freeze the app.
    4. When the answer arrives, we hand it back to the main thread, which
       starts typing it (on another background thread, since typing takes
       a while) or shows it in the popup. Errors always go to the popup.
    5. While typing, the status shows the time left. Pressing the shortcut
       again stops the typing.

Why the main thread matters:
    Mac and Windows both want one thread in charge of windows and menus. So
    anything that touches the UI goes through ui.run_on_main(...), which
    means "run this function on the main thread as soon as it's free".
"""

import logging
import threading

import ai_client
import clipboard
import hotkey
import settings
import typist

log = logging.getLogger("clipask")

THINKING_TITLE = "Thinking…"  # shown while waiting for the AI

# Free providers that can step in when the chosen one is overloaded or
# rate-limited, in order of preference.
BACKUP_PROVIDERS = ("groq", "gemini")

OUTPUT_LABELS = {
    "type": "Type It Out",
    "popup": "Show in Popup",
}

# Where to find ClipAsk's menu, for use in messages.
OPEN_MENU_HINT = (
    "Right-click the ClipAsk icon near the clock"
    if settings.IS_WINDOWS
    else "Click \"ClipAsk\" in the menu bar"
)

PERMISSION_HELP = f"""ClipAsk can't see the {hotkey.HOTKEY_LABEL} shortcut yet, because macOS hasn't given it permission.

1. Open System Settings → Privacy & Security → Input Monitoring.
2. Turn on ClipAsk. If you're running app.py instead of ClipAsk.app, turn on the app you started it from (Terminal or VS Code), or "Python" if Start at Login started it.
3. Do the same under Privacy & Security → Accessibility.
4. Quit ClipAsk from the menu bar and start it again.

Until then, you can use "Ask About Clipboard" in the ClipAsk menu."""

TYPING_PERMISSION_HELP = """ClipAsk can't type for you yet, because macOS hasn't given it the Accessibility permission.

1. Open System Settings → Privacy & Security → Accessibility.
2. Turn on ClipAsk. If you're running app.py instead of ClipAsk.app, turn on the app you started it from (Terminal or VS Code).
3. Quit ClipAsk from the menu bar and start it again.

Or choose ClipAsk → Answer Output → Show in Popup."""


def format_seconds(seconds):
    """65 -> "1:05" """
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


class Assistant:
    def __init__(self, ui):
        self.ui = ui
        self.settings = settings.load_settings()
        self.typist = typist.Typist()
        self.is_busy = False  # True while waiting for an answer
        self.hotkey_listener = hotkey.HotkeyListener(on_activate=self._on_hotkey_pressed)

    def start(self):
        """Runs once the app is up and running."""
        self.hotkey_listener.start()
        if not hotkey.has_keyboard_permission():
            hotkey.request_keyboard_permission()
            self.ui.show_popup(PERMISSION_HELP, title="ClipAsk needs a permission")

    def quit(self):
        self.typist.stop()
        self.hotkey_listener.stop()
        self.ui.quit()

    # ------------------------------------------------------------------
    # Information for the menu
    # ------------------------------------------------------------------

    @property
    def is_typing(self):
        return self.typist.is_typing

    def has_api_key(self, provider):
        try:
            return settings.get_api_key(provider) is not None
        except settings.SettingsError:
            return False

    def backup_provider(self):
        """
        The free provider to ask instead when the chosen one is busy, or None.
        Only free providers are used as backups, so a paid service is never
        used without you choosing it, and only if its key is saved.
        """
        if ai_client.PROVIDERS[self.settings.provider].is_local:
            return None  # offline means offline: never send questions to the internet
        for provider in BACKUP_PROVIDERS:
            if provider != self.settings.provider and self.has_api_key(provider):
                return provider
        return None

    def backup_label(self):
        """The text for the greyed-out "Backup If Busy" line in the menu."""
        backup = self.backup_provider()
        if backup:
            return f"Backup If Busy: {ai_client.PROVIDERS[backup].label}"
        if ai_client.PROVIDERS[self.settings.provider].is_local:
            return "Backup If Busy: none (offline)"
        return "Backup If Busy: none (add a Groq key)"

    # ------------------------------------------------------------------
    # Asking the AI
    # ------------------------------------------------------------------

    def _on_hotkey_pressed(self):
        # Runs on pynput's thread: hand the work to the main thread.
        self.ui.run_on_main(self.ask_or_stop)

    def ask_or_stop(self):
        """The shortcut (and first menu item) starts asking, or stops typing."""
        if self.typist.is_typing:
            self.typist.stop()
        else:
            self.ask_about_clipboard()

    def ask_about_clipboard(self):
        """Read the clipboard and start asking the AI (runs on the main thread)."""
        if self.is_busy:  # already waiting for an answer
            return

        if self.settings.output_mode == "type" and not typist.can_type():
            self.show_error(TYPING_PERMISSION_HELP)
            return

        try:
            question = clipboard.get_clipboard_text()
        except clipboard.ClipboardError as error:
            self.show_error(str(error))
            return
        if not question.strip():
            self.show_error(
                "Your clipboard is empty, or it holds something that isn't text (like an image).\n\n"
                f"Select some text, press {hotkey.COPY_LABEL} to copy it, then press {hotkey.HOTKEY_LABEL} again."
            )
            return

        provider = self.settings.provider
        info = ai_client.PROVIDERS[provider]
        try:
            api_key = settings.get_api_key(provider)
        except settings.SettingsError as error:
            self.show_error(str(error))
            return
        if not api_key and info.needs_key:
            self.show_error(
                f"No {info.label} API key is saved yet.\n\n"
                f"{OPEN_MENU_HINT} → API Keys → \"{info.label}…\" and paste your key.\n\n"
                f"You can create a key at {info.key_url}"
            )
            return

        # Who to ask: the chosen provider first, then the backup (if any).
        attempts = [(provider, self.settings.model, api_key or "")]
        backup = self.backup_provider()
        if backup:
            try:
                attempts.append((backup, self.settings.models.get(backup) or ai_client.PROVIDERS[backup].default_model,
                                 settings.get_api_key(backup)))
            except settings.SettingsError:
                pass  # can't read the backup's key: just go without it

        self.is_busy = True
        self.ui.set_status(THINKING_TITLE)
        worker = threading.Thread(
            target=self._ask_ai_in_background,
            args=(attempts, question, self.settings.system_prompt),
            daemon=True,  # don't keep the app alive if you quit while waiting
        )
        worker.start()

    def _ask_ai_in_background(self, attempts, question, system_prompt):
        """
        Runs on a background thread. Must NOT touch windows or menus.

        `attempts` is a list of (provider, model, api_key): the chosen
        provider, then the backup. The backup is only asked if the first
        one failed because it was busy (not, say, because of a wrong key).
        """
        errors = []
        try:
            for provider, model, api_key in attempts:
                if errors:  # this is the backup: show that in the status
                    self.ui.run_on_main(self._set_busy_status, f"Thinking… ({ai_client.PROVIDERS[provider].label})")
                try:
                    answer = ai_client.ask(provider, model, api_key, question, system_prompt)
                    self.ui.run_on_main(self._finish, answer, False)
                    return
                except ai_client.AIError as error:
                    errors.append(str(error))
                    if not error.can_try_backup:
                        break
            self.ui.run_on_main(self._finish, "\n\nThe backup didn't work either:\n\n".join(errors), True)
        except Exception as error:  # a bug: still report it, don't stay stuck on "Thinking…"
            log.exception("Unexpected error while asking the AI")
            self.ui.run_on_main(self._finish, f"Unexpected error: {error!r}", True)

    def _set_busy_status(self, text):
        if self.is_busy:
            self.ui.set_status(text)

    def _finish(self, text, is_error):
        """Back on the main thread: deliver the answer, or show the error."""
        self.is_busy = False
        self.ui.set_status(None)
        if is_error:
            self.show_error(text)
        elif self.settings.output_mode == "type":
            self._start_typing(text)
        else:
            self.ui.show_popup(text)

    def show_error(self, message):
        self.ui.show_popup(message, title="ClipAsk: something went wrong", is_error=True)

    # ------------------------------------------------------------------
    # Typing the answer
    # ------------------------------------------------------------------

    def _start_typing(self, answer):
        # If an earlier popup has the keyboard focus, close it so the typing
        # goes to the app you were using.
        self.ui.prepare_for_typing()
        text = typist.prepare_text(answer)
        seconds = len(text) * typist.seconds_per_character(self.settings.typing_wpm)
        self.ui.set_status(f"Typing… {format_seconds(seconds)}")
        self.typist.start(
            text,
            self.settings.typing_wpm,
            on_progress=lambda seconds_left: self.ui.run_on_main(self._typing_progress, seconds_left),
            on_done=lambda was_stopped: self.ui.run_on_main(self._typing_done),
        )
        self.ui.refresh_menu()

    def _typing_progress(self, seconds_left):
        if self.typist.is_typing:
            self.ui.set_status(f"Typing… {format_seconds(seconds_left)}")

    def _typing_done(self):
        self.ui.set_status(None)
        self.ui.refresh_menu()

    # ------------------------------------------------------------------
    # Changing settings (the menu items call these)
    # ------------------------------------------------------------------

    def choose_output(self, mode):
        self.settings.output_mode = mode
        self._save_settings()

    def choose_provider(self, provider):
        self.settings.provider = provider
        self._save_settings()

    def change_typing_speed(self):
        text = self.ui.ask_for_text(
            title="Typing Speed",
            message=(
                "How fast ClipAsk types, in words per minute.\n"
                f"25 is a relaxed human speed; 60 is fast. Any number from "
                f"{settings.MIN_TYPING_WPM} to {settings.MAX_TYPING_WPM}."
            ),
            default_text=str(self.settings.typing_wpm),
        )
        if text is None:
            return
        try:
            wpm = int(text.strip())
        except ValueError:
            wpm = 0
        if not settings.MIN_TYPING_WPM <= wpm <= settings.MAX_TYPING_WPM:
            self.show_error(
                f"\"{text.strip()}\" isn't a valid typing speed. "
                f"Use a whole number from {settings.MIN_TYPING_WPM} to {settings.MAX_TYPING_WPM}."
            )
            return
        self.settings.typing_wpm = wpm
        self._save_settings()

    def change_model(self):
        provider = self.settings.provider
        info = ai_client.PROVIDERS[provider]
        text = self.ui.ask_for_text(
            title=f"{info.label} Model",
            message=(
                f"Type the name of the {info.label} model to use.\n"
                f"Leave it empty to go back to the default ({info.default_model})."
            ),
            default_text=self.settings.model,
        )
        if text is None:  # Cancel
            return
        self.settings.models[provider] = text.strip() or info.default_model
        self._save_settings()

    def set_api_key(self, provider):
        info = ai_client.PROVIDERS[provider]
        try:
            current_key = settings.get_api_key(provider)
        except settings.SettingsError as error:
            self.show_error(str(error))
            return
        status = f"A key is saved (ending in …{current_key[-4:]})." if current_key else "No key is saved yet."
        paste_shortcut = "Ctrl+V" if settings.IS_WINDOWS else "⌘V"
        text = self.ui.ask_for_text(
            title=f"{info.label} API Key",
            message=(
                f"{status}\n\nPaste a new key below with {paste_shortcut}. It is stored in the "
                f"{settings.KEY_STORE_NAME}, never in a plain file.\n\nCreate a key at {info.key_url}"
            ),
            secure=True,
        )
        if text is None or not text.strip():  # Cancel, or nothing typed: keep the old key
            return
        try:
            settings.set_api_key(provider, text.strip())
        except settings.SettingsError as error:
            self.show_error(str(error))
        self.ui.refresh_menu()

    def edit_system_prompt(self):
        new_line_hint = "" if settings.IS_WINDOWS else "\n\nPress Option+Return to start a new line."
        text = self.ui.ask_for_text(
            title="System Prompt",
            message=(
                "Optional instructions sent along with every question, for example "
                f"\"Answer in one short paragraph.\" Leave empty for none.{new_line_hint}"
            ),
            default_text=self.settings.system_prompt,
            multiline=True,
        )
        if text is None:
            return
        self.settings.system_prompt = text.strip()
        self._save_settings()

    def toggle_start_at_login(self):
        try:
            settings.set_start_at_login(not settings.is_start_at_login_enabled())
        except settings.SettingsError as error:
            self.show_error(str(error))
        self.ui.refresh_menu()

    def _save_settings(self):
        try:
            settings.save_settings(self.settings)
        except settings.SettingsError as error:
            self.show_error(str(error))
        self.ui.refresh_menu()
