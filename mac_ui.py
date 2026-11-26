"""
mac_ui.py - the Mac version of ClipAsk's window dressing.

What this module does, in simple words:
    It creates the menu-bar item and its menu (using the `rumps` library),
    and gives assistant.py the functions it needs to show things on screen.
    The real work happens in assistant.py, which the Windows version shares.
"""

import rumps
from AppKit import NSApp, NSApplication, NSApplicationActivationPolicyAccessory
from PyObjCTools import AppHelper

import ai_client
import assistant
import hotkey
import settings
from popup import Popup

APP_NAME = "ClipAsk"
IDLE_TITLE = "ClipAsk"  # shown in the menu bar normally


class MacUI(rumps.App):
    def __init__(self):
        # quit_button=None: we add our own Quit item, which also stops the
        # keyboard listener.
        super().__init__(APP_NAME, title=IDLE_TITLE, quit_button=None)
        self.popup = Popup()
        self.assistant = assistant.Assistant(ui=self)
        self._build_menu()

    # ------------------------------------------------------------------
    # The functions assistant.py uses (see the list in assistant.py)
    # ------------------------------------------------------------------

    def run_on_main(self, function, *args):
        AppHelper.callAfter(function, *args)

    def set_status(self, text):
        self.title = text or IDLE_TITLE

    def show_popup(self, text, title="ClipAsk", is_error=False):
        self.popup.show(text, title=title, is_error=is_error)

    def prepare_for_typing(self):
        self.popup.close()

    def ask_for_text(self, title, message, default_text="", secure=False, multiline=False):
        """Show a dialog with a text box. Returns the text, or None for Cancel."""
        window = rumps.Window(
            title=title,
            message=message,
            default_text=default_text,
            ok="Save",
            cancel="Cancel",
            dimensions=(420, 110) if multiline else (320, 24),
            secure=secure,
        )
        if multiline:
            # rumps' text box is one long line by default; let it wrap.
            # (`_textfield` is rumps' own name for the box inside its dialog.)
            cell = window._textfield.cell()
            cell.setWraps_(True)
            cell.setScrollable_(False)
        # A menu-bar app isn't the active app, so the dialog would open
        # behind your other windows. Bring ClipAsk to the front first.
        NSApp.activateIgnoringOtherApps_(True)
        response = window.run()
        return response.text if response.clicked == 1 else None

    def quit(self):
        rumps.quit_application()

    # ------------------------------------------------------------------
    # Menu
    # ------------------------------------------------------------------

    def _build_menu(self):
        self.ask_item = rumps.MenuItem("Ask About Clipboard", callback=self.on_ask_clicked)

        self.provider_menu = rumps.MenuItem("Provider")
        self.provider_items = {}  # provider id -> its menu item
        for provider_id, info in ai_client.PROVIDERS.items():
            item = rumps.MenuItem(info.label, callback=self.on_provider_chosen)
            self.provider_menu.add(item)
            self.provider_items[provider_id] = item

        self.output_menu = rumps.MenuItem("Answer Output")
        self.output_items = {}  # "type"/"popup" -> its menu item
        for mode in settings.OUTPUT_MODES:
            item = rumps.MenuItem(assistant.OUTPUT_LABELS[mode], callback=self.on_output_chosen)
            self.output_menu.add(item)
            self.output_items[mode] = item

        self.api_keys_menu = rumps.MenuItem("API Keys")
        self.api_key_items = {}  # provider id -> its menu item
        for provider_id, info in ai_client.PROVIDERS.items():
            if not info.needs_key:
                continue
            item = rumps.MenuItem(f"{info.label}…", callback=self.on_set_api_key)
            self.api_keys_menu.add(item)
            self.api_key_items[provider_id] = item

        self.speed_item = rumps.MenuItem("Typing Speed…", callback=self.on_change_typing_speed)
        self.model_item = rumps.MenuItem("Model…", callback=self.on_change_model)
        # An item without a callback is greyed out: it's just information.
        self.backup_item = rumps.MenuItem("Backup If Busy")
        self.login_item = rumps.MenuItem("Start at Login", callback=self.on_toggle_start_at_login)

        self.menu = [
            self.ask_item,
            None,  # None draws a separator line
            self.output_menu,
            self.speed_item,
            None,
            self.provider_menu,
            self.model_item,
            self.backup_item,
            self.api_keys_menu,
            rumps.MenuItem("System Prompt…", callback=self.on_edit_system_prompt),
            None,
            self.login_item,
            None,
            rumps.MenuItem("Quit ClipAsk", callback=self.on_quit),
        ]
        self.refresh_menu()

    def refresh_menu(self):
        """Update the menu's titles and check marks to match the settings."""
        brain = self.assistant
        current = brain.settings
        if brain.is_typing:
            self.ask_item.title = f"Stop Typing   {hotkey.HOTKEY_LABEL}"
        else:
            self.ask_item.title = f"Ask About Clipboard   {hotkey.HOTKEY_LABEL}"

        for mode, item in self.output_items.items():
            item.state = 1 if mode == current.output_mode else 0  # 1 = check mark
        self.output_menu.title = f"Answer Output: {assistant.OUTPUT_LABELS[current.output_mode]}"
        self.speed_item.title = f"Typing Speed: {current.typing_wpm} WPM…"

        for provider_id, item in self.provider_items.items():
            item.state = 1 if provider_id == current.provider else 0
        self.provider_menu.title = f"Provider: {ai_client.PROVIDERS[current.provider].label}"
        self.model_item.title = f"Model: {current.model}…"

        for provider_id, item in self.api_key_items.items():
            label = ai_client.PROVIDERS[provider_id].label
            item.title = f"{label}…" + ("" if brain.has_api_key(provider_id) else "  (not set)")
        self.backup_item.title = brain.backup_label()

        self.login_item.state = 1 if settings.is_start_at_login_enabled() else 0

    # What each menu item does. rumps passes the clicked item as `sender`.

    def on_ask_clicked(self, _sender):
        self.assistant.ask_or_stop()

    def on_output_chosen(self, sender):
        self.assistant.choose_output(next(m for m, item in self.output_items.items() if item is sender))

    def on_provider_chosen(self, sender):
        self.assistant.choose_provider(next(p for p, item in self.provider_items.items() if item is sender))

    def on_set_api_key(self, sender):
        self.assistant.set_api_key(next(p for p, item in self.api_key_items.items() if item is sender))

    def on_change_typing_speed(self, _sender):
        self.assistant.change_typing_speed()

    def on_change_model(self, _sender):
        self.assistant.change_model()

    def on_edit_system_prompt(self, _sender):
        self.assistant.edit_system_prompt()

    def on_toggle_start_at_login(self, _sender):
        self.assistant.toggle_start_at_login()

    def on_quit(self, _sender):
        self.assistant.quit()


def run():
    # Menu-bar only: no Dock icon. (The packaged .app also sets LSUIElement
    # in its Info.plist; this line covers running `python app.py`.)
    NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    app = MacUI()
    AppHelper.callAfter(app.assistant.start)  # runs as soon as app.run() starts the event loop
    app.run()
