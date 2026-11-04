"""
tests/windows_smoke.py - tests the installed ClipAsk on a real Windows machine.

GitHub Actions runs this (see .github/workflows/windows.yml). It uses the copy
install.ps1 installed, and a fake AI, so it needs no API key. It really types
into Notepad, really shows the windows, and saves screenshots.
"""

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import traceback

INSTALL_DIR = os.path.join(os.environ["USERPROFILE"], ".clipask")
sys.path.insert(0, INSTALL_DIR)

from PIL import ImageGrab  # noqa: E402
from pynput import keyboard  # noqa: E402

import ai_client  # noqa: E402
import clipboard  # noqa: E402
import hotkey  # noqa: E402
import settings  # noqa: E402
import windows_ui  # noqa: E402

SCREENSHOTS = os.path.abspath("screenshots")
os.makedirs(SCREENSHOTS, exist_ok=True)
user32 = windows_ui.user32
keys = keyboard.Controller()
Key = keyboard.Key
failures = []


def check(name, passed, detail=""):
    print(f"{'PASS' if passed else 'FAIL'}  {name}" + (f"  [{detail}]" if detail != "" else ""), flush=True)
    if not passed:
        failures.append(name)


def screenshot(name):
    try:
        ImageGrab.grab(all_screens=True).save(os.path.join(SCREENSHOTS, f"{name}.png"))
    except Exception as error:
        print(f"(screenshot {name} failed: {error})", flush=True)


def wait_until(condition, seconds=10):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


def press(*combo):
    """Press keys together, e.g. press(Key.ctrl, "a")."""
    for key in combo:
        keys.press(key)
    for key in reversed(combo):
        keys.release(key)
    time.sleep(0.2)


# ----- Things that need no windows -----


def test_basics():
    check("settings folder is in APPDATA", settings.SUPPORT_FOLDER.startswith(os.environ["APPDATA"]), settings.SUPPORT_FOLDER)
    check("key store name", settings.KEY_STORE_NAME == "Windows Credential Manager")
    check("key store backend", "Windows" in type(settings.keyring.get_keyring()).__module__, type(settings.keyring.get_keyring()).__module__)

    settings.set_api_key("smoke-test", "secret-1234")
    check("save and read an API key", settings.get_api_key("smoke-test") == "secret-1234")
    settings.keyring.delete_password(settings.KEYCHAIN_SERVICE, "smoke-test")
    check("missing API key reads as None", settings.get_api_key("smoke-test") is None)

    loaded = settings.load_settings()
    check("default provider", loaded.provider == "gemini")
    loaded.typing_wpm = 77
    settings.save_settings(loaded)
    check("settings file round trip", settings.load_settings().typing_wpm == 77)
    os.remove(settings.SETTINGS_FILE)

    text = "héllo 👋 世界\nline two"
    clipboard.set_clipboard_text(text)
    check("clipboard round trip", clipboard.get_clipboard_text().replace("\r\n", "\n") == text)

    # A real HTTPS call: this proves certificates and networking work.
    try:
        ai_client.ask("groq", ai_client.PROVIDERS["groq"].default_model, "bad-key", "hi")
        check("wrong key is rejected", False)
    except ai_client.AIError as error:
        check("wrong key is rejected over the real network", "rejected" in str(error), str(error).splitlines()[0])

    settings.set_start_at_login(True)
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, settings.WINDOWS_RUN_KEY) as key:
        command = winreg.QueryValueEx(key, settings.WINDOWS_RUN_NAME)[0]
    check("start at login on", settings.is_start_at_login_enabled() and "pythonw.exe" in command and "app.py" in command, command)
    settings.set_start_at_login(False)
    check("start at login off", not settings.is_start_at_login_enabled())
    settings.set_start_at_login(False)  # turning it off twice must be fine


def test_hotkey():
    check("nothing held at the start", hotkey.modifiers_held_now() == set(), hotkey.modifiers_held_now())
    keys.press(Key.ctrl)
    keys.press(Key.alt)
    time.sleep(0.2)
    check("sees Ctrl+Alt held", hotkey.modifiers_held_now() == {"control", "option"}, hotkey.modifiers_held_now())

    fired = []
    listener = hotkey.HotkeyListener(lambda: fired.append(1))
    letter_a = keyboard.KeyCode.from_vk(0x41)
    listener._on_press(letter_a, True)
    check("program-made key press is ignored", not fired)
    listener._on_press(letter_a, False)
    listener._on_press(letter_a, False)  # key repeat while held
    check("real Ctrl+Alt+A fires once", len(fired) == 1, len(fired))
    listener._on_release(letter_a, False)
    listener._on_press(keyboard.KeyCode.from_vk(0x42), False)
    check("Ctrl+Alt+B doesn't fire", len(fired) == 1)
    keys.release(Key.alt)
    keys.release(Key.ctrl)
    time.sleep(0.2)

    # After Ctrl+Alt+Delete the key-up events never arrive.
    listener._held_modifiers = {"control", "option"}
    listener._on_press(letter_a, False)
    check("plain A after Ctrl+Alt+Delete doesn't fire", len(fired) == 1)

    # What pynput really reports for this shortcut on Windows.
    seen = []
    spy = keyboard.Listener(on_press=lambda key, injected: seen.append((key, injected)))
    spy.start()
    spy.wait()
    time.sleep(0.3)
    press(Key.ctrl, Key.alt, "a")
    spy.stop()
    letters = [(key, injected) for key, injected in seen if getattr(key, "vk", None) == 0x41]
    check("listener reports A as key code 0x41, marked as program-made", letters and letters[0][1], seen)


# ----- The real app, with a fake AI -----


class Notepad:
    def __init__(self):
        self.process = subprocess.Popen(["notepad.exe"])
        self.window = None
        wait_until(self._find)
        self.focus()

    def _find(self):
        self.window = user32.FindWindowW("Notepad", None)
        return bool(self.window)

    def focus(self):
        user32.SetForegroundWindow(self.window)
        time.sleep(0.4)

    def text(self):
        self.focus()
        press(Key.ctrl, "a")
        press(Key.ctrl, "c")
        press(Key.right)
        return clipboard.get_clipboard_text().replace("\r\n", "\n")

    def clear(self):
        self.focus()
        press(Key.ctrl, "a")
        press(Key.delete)


user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
user32.FindWindowW.restype = ctypes.c_void_p


def test_app(ui):
    def on_main(function, *args):
        """Run something on the app's main thread and wait for the result."""
        finished = threading.Event()
        result = []

        def task():
            try:
                result.append(function(*args))
            finally:
                finished.set()

        ui.run_on_main(task)
        finished.wait(30)
        return result[0] if result else None

    brain = ui.assistant
    popup = ui.popup
    check("tray icon is showing", wait_until(lambda: ui.icon.visible), ui.icon.visible)
    check("keyboard listener is running", wait_until(lambda: brain.hotkey_listener._listener is not None))

    notepad = Notepad()
    check("Notepad is in front", int(user32.GetForegroundWindow() or 0) == int(notepad.window or -1))
    time.sleep(0.3)
    check("remembers Notepad as the last app", int(ui.focus.last_app_window or 0) == int(notepad.window or -1))

    # No API key saved yet.
    clipboard.set_clipboard_text("What is 2 + 2?")
    on_main(brain.ask_or_stop)
    time.sleep(0.7)
    check("no-key error appears", popup.is_visible and "No Google Gemini API key" in popup.answer, popup.answer[:50])
    check("popup has the focus", int(user32.GetForegroundWindow() or 0) == on_main(popup._window_handle))
    screenshot("1-error-no-key")
    press(Key.esc)
    time.sleep(0.5)
    check("Esc closes the popup", not popup.is_visible)
    check("focus returns to Notepad", int(user32.GetForegroundWindow() or 0) == int(notepad.window or -1))

    # Empty clipboard.
    clipboard.set_clipboard_text("   ")
    on_main(brain.ask_or_stop)
    time.sleep(0.5)
    check("empty clipboard error", "clipboard is empty" in popup.answer and "Ctrl+C" in popup.answer)
    on_main(popup.close)

    # Typing a code answer, with a fake AI.
    settings.set_api_key("gemini", "fake-key")
    on_main(ui.refresh_menu)
    code = 'int main(void) {\n    printf("Hi #1 {ok}!\\n");\n    return 0;\n}'
    ai_client.ask = lambda *_args: "Here is the program:\n```c\n" + code + "\n```\nCompile it with gcc."
    brain.settings.typing_wpm = 300
    clipboard.set_clipboard_text("Write some C")
    notepad.clear()
    on_main(brain.ask_or_stop)
    check("status shows typing", wait_until(lambda: ui.icon.title.startswith("ClipAsk: Typing"), 3), ui.icon.title)
    check("menu offers Stop Typing", wait_until(lambda: brain.is_typing, 3) and "Stop Typing" in str(list(ui.icon.menu)[0]), str(list(ui.icon.menu)[0]))
    screenshot("2-typing")
    wait_until(lambda: not brain.is_typing, 30)
    time.sleep(0.3)
    check("status back to idle", ui.icon.title == "ClipAsk", ui.icon.title)
    typed = notepad.text()
    check("only the code is typed, correctly, into Notepad", typed == code, repr(typed))
    screenshot("3-typed")

    # Stopping early.
    ai_client.ask = lambda *_args: "x" * 400
    brain.settings.typing_wpm = 60
    clipboard.set_clipboard_text("Long answer please")
    notepad.clear()
    on_main(brain.ask_or_stop)
    wait_until(lambda: brain.is_typing, 3)
    time.sleep(1.5)
    on_main(brain.ask_or_stop)
    wait_until(lambda: not brain.is_typing, 3)
    count = len(notepad.text())
    check("the shortcut stops typing early", 0 < count < 100, count)

    # Typing after a popup had the focus (like after using the tray menu).
    ai_client.ask = lambda *_args: "back in notepad"
    brain.settings.typing_wpm = 300
    notepad.clear()
    on_main(brain.show_error, "An old error")
    time.sleep(0.5)
    clipboard.set_clipboard_text("Another question")
    on_main(brain.ask_or_stop)
    wait_until(lambda: brain.is_typing, 3)
    wait_until(lambda: not brain.is_typing, 15)
    check("focus goes back before typing", notepad.text() == "back in notepad", notepad.text())

    # Popup output.
    long_answer = "Here is a long answer.\n\n" + " ".join(f"Sentence number {n} explains a little more about the topic." for n in range(80))
    ai_client.ask = lambda *_args: long_answer
    on_main(brain.choose_output, "popup")
    clipboard.set_clipboard_text("Long one")
    on_main(brain.ask_or_stop)
    check("long answer in popup", wait_until(lambda: popup.is_visible and popup.answer == long_answer, 5))
    time.sleep(0.5)
    height = on_main(popup.window.winfo_height)
    check("long answer window stops at the maximum height", height <= windows_ui.MAX_HEIGHT * ui.scale + 2, height)
    screenshot("4-popup-long")
    on_main(popup.copy_button.invoke)
    time.sleep(0.3)
    check("Copy button copies the answer", clipboard.get_clipboard_text() == long_answer)
    check("Copy button confirms", "Copied" in on_main(popup.copy_button.cget, "text"))
    on_main(popup.close)

    ai_client.ask = lambda *_args: "Tokyo"
    clipboard.set_clipboard_text("Capital of Japan?")
    on_main(brain.ask_or_stop)
    wait_until(lambda: popup.is_visible and popup.answer == "Tokyo", 5)
    time.sleep(0.5)
    short_height = on_main(popup.window.winfo_height)
    check("short answer gets a small window", short_height < height, short_height)
    screenshot("5-popup-short")
    on_main(popup.close)
    on_main(brain.choose_output, "type")

    # Backup provider when the first one is busy.
    settings.set_api_key("groq", "fake-groq-key")

    def busy_gemini(provider, *_args):
        if provider == "gemini":
            raise ai_client.AIError("Gemini is busy", can_try_backup=True)
        return f"answer from {provider}"

    ai_client.ask = busy_gemini
    notepad.clear()
    clipboard.set_clipboard_text("Are you busy?")
    on_main(brain.ask_or_stop)
    wait_until(lambda: brain.is_typing, 5)
    wait_until(lambda: not brain.is_typing, 15)
    check("Groq steps in when Gemini is busy", notepad.text() == "answer from groq", notepad.text())
    settings.keyring.delete_password(settings.KEYCHAIN_SERVICE, "groq")

    # Dialogs. The app must keep working while one is open.
    def open_dialog(function, *args):
        ui.run_on_main(function, *args)
        time.sleep(1.0)

    open_dialog(brain.change_typing_speed)
    screenshot("6-dialog-speed")
    keys.type("120")
    press(Key.enter)
    check("typing speed dialog", wait_until(lambda: brain.settings.typing_wpm == 120, 3), brain.settings.typing_wpm)

    open_dialog(brain.change_typing_speed)
    keys.type("abc")
    press(Key.enter)
    time.sleep(0.5)
    check("bad typing speed is refused", brain.settings.typing_wpm == 120 and popup.is_visible, brain.settings.typing_wpm)
    on_main(popup.close)

    open_dialog(brain.set_api_key, "openai")
    screenshot("7-dialog-key")
    keys.type("sk-test-key")
    press(Key.enter)
    check("API key dialog saves to the Credential Manager", wait_until(lambda: settings.get_api_key("openai") == "sk-test-key", 3))
    on_main(ui.refresh_menu)
    settings.keyring.delete_password(settings.KEYCHAIN_SERVICE, "openai")

    open_dialog(brain.edit_system_prompt)
    screenshot("8-dialog-prompt")
    before = brain.settings.system_prompt
    press(Key.esc)
    time.sleep(0.5)
    check("Esc cancels a dialog", brain.settings.system_prompt == before and not ui._dialog_open)

    # The menu.
    on_main(ui.refresh_menu)
    names = [str(item) for item in ui.icon.menu if str(item) != "- - - -"]
    print("Menu:", names, flush=True)
    check("menu shows the settings", any("Provider: Google Gemini" in name for name in names) and any("Typing Speed: 120 WPM" in name for name in names))
    item = next(item for item in ui.icon.menu if str(item).startswith("Typing Speed"))
    check("tray clicks reach the main thread", callable(item))

    settings.keyring.delete_password(settings.KEYCHAIN_SERVICE, "gemini")
    notepad.process.kill()


def run_app_tests():
    ui = windows_ui.WindowsUI()
    original_ask = ai_client.ask

    def driver():
        try:
            test_app(ui)
        except Exception:
            traceback.print_exc()
            check("app tests finished", False)
        finally:
            ai_client.ask = original_ask
            ui.run_on_main(ui.assistant.quit)

    threading.Thread(target=driver, daemon=True).start()
    ui.start()  # returns when the app quits
    check("quit closes the app", True)


# ----- Starting and restarting as a separate program -----


def running_pid():
    try:
        with open(os.path.join(settings.SUPPORT_FOLDER, "clipask.pid")) as pid_file:
            return int(pid_file.read().strip())
    except (OSError, ValueError):
        return None


def is_running(pid):
    output = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in output


def test_background():
    python = os.path.join(INSTALL_DIR, ".venv", "Scripts", "python.exe")
    app = os.path.join(INSTALL_DIR, "app.py")

    def start():
        subprocess.run([python, app, "--background"], check=True, cwd=INSTALL_DIR)

    pid_file = os.path.join(settings.SUPPORT_FOLDER, "clipask.pid")
    if os.path.exists(pid_file):
        os.remove(pid_file)
    start()
    check("background start writes its PID", wait_until(lambda: running_pid() is not None, 20))
    first = running_pid()
    time.sleep(5)
    check("background copy keeps running", first is not None and is_running(first), first)
    screenshot("9-background")

    start()
    check("second start replaces the first", wait_until(lambda: running_pid() not in (None, first), 20), running_pid())
    second = running_pid()
    time.sleep(3)
    check("first copy has stopped", not is_running(first))
    check("second copy is running", second is not None and is_running(second), second)
    subprocess.run(["taskkill", "/F", "/PID", str(second)], capture_output=True)


def main():
    for test in (test_basics, test_hotkey, run_app_tests, test_background):
        print(f"\n===== {test.__name__} =====", flush=True)
        try:
            test()
        except Exception:
            traceback.print_exc()
            check(f"{test.__name__} finished", False)
    print(f"\n{len(failures)} failed: {failures}" if failures else "\nALL PASSED", flush=True)
    os._exit(1 if failures else 0)


if __name__ == "__main__":
    main()
