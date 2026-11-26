"""
windows_ui.py - the Windows version of ClipAsk's window dressing.

What this module does, in simple words:
    It creates the tray icon near the clock and its menu (using the
    `pystray` library), the floating window for errors and answers, and the
    small dialogs (using `tkinter`, which comes with Python). It gives
    assistant.py the functions it needs to show things on screen. The real
    work happens in assistant.py, which the Mac version shares.

    The tray icon has no room for text, so the status shows in two ways:
    the icon turns orange while ClipAsk is busy, and hovering over it shows
    "Thinking…" or the time left while typing.

The threads here:
    tkinter must only be used from the main thread, and the tray icon runs
    on its own thread. So tray clicks and background work put their function
    on a queue, and the main thread checks that queue 20 times a second.

Keeping the keyboard focus in the right place:
    Unlike on a Mac, opening the tray menu takes the keyboard focus away
    from the app you were using, and ClipAsk would type into nothing. So
    FocusKeeper remembers the last real app you used, and goes back to it
    before typing.
"""

import ctypes
import logging
import os
import queue
import tkinter as tk
from ctypes import wintypes
from tkinter import font as tkfont

import pystray
from PIL import Image, ImageDraw, ImageTk

import ai_client
import assistant
import clipboard
import hotkey
import settings

log = logging.getLogger("clipask")

# Sizes, in points at normal (100%) display scaling.
WIDTH = 500
MIN_HEIGHT = 120
MAX_HEIGHT = 520
MARGIN = 12

IDLE_COLOR = "#2563eb"  # blue
BUSY_COLOR = "#f59e0b"  # orange

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# The taskbar and tray's own windows: these aren't apps you'd type into.
_TASKBAR_WINDOWS = {
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
    "XamlExplorerHostIslandWindow",
}


class FocusKeeper:
    """Remembers the last real app you used, and can go back to it."""

    def __init__(self):
        self.last_app_window = None

    def update(self):
        """Called often: note which app is in front, if it's a real one."""
        window = user32.GetForegroundWindow()
        if window and self._is_app_window(window):
            self.last_app_window = window

    def restore(self):
        """If the focus is on ClipAsk or the tray, go back to the last app."""
        window = self.last_app_window
        if window and user32.IsWindow(window) and user32.GetForegroundWindow() != window:
            self.bring_to_front(window)

    def bring_to_front(self, window):
        """
        Windows normally refuses to let a background app change the focus.
        Briefly joining the input of the window that's in front is allowed.
        """
        front = user32.GetForegroundWindow()
        front_thread = user32.GetWindowThreadProcessId(front, None) if front else 0
        our_thread = kernel32.GetCurrentThreadId()
        joined = bool(front_thread) and front_thread != our_thread
        if joined:
            user32.AttachThreadInput(our_thread, front_thread, True)
        user32.SetForegroundWindow(window)
        if joined:
            user32.AttachThreadInput(our_thread, front_thread, False)

    def _is_app_window(self, window):
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
        if process_id.value == os.getpid():
            return False
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(window, class_name, 256)
        return class_name.value not in _TASKBAR_WINDOWS


class Popup:
    """The floating window. It's built once and reused."""

    def __init__(self, ui):
        self.ui = ui
        self.answer = ""
        self.window = window = tk.Toplevel(ui.root)
        window.withdraw()
        window.attributes("-topmost", True)  # stay above normal windows
        window.protocol("WM_DELETE_WINDOW", self.close)  # the X button
        margin = int(MARGIN * ui.scale)

        self.buttons = tk.Frame(window)
        self.buttons.pack(side="bottom", fill="x", padx=margin, pady=margin)
        tk.Button(self.buttons, text="Close", width=10, command=self.close).pack(side="right")
        self.copy_button = tk.Button(self.buttons, text="Copy", width=10, command=self.copy_answer)
        self.copy_button.pack(side="right", padx=(0, margin))

        body = tk.Frame(window)
        body.pack(side="top", fill="both", expand=True, padx=margin, pady=(margin, 0))
        # The scrollbar sits in a fixed-width slot, so that hiding it doesn't
        # change the width of the text.
        slot = tk.Frame(body, width=int(17 * ui.scale))
        slot.pack(side="right", fill="y")
        slot.pack_propagate(False)
        self.scrollbar = tk.Scrollbar(slot)
        self.font = tkfont.Font(family="Segoe UI", size=11)
        self.text = tk.Text(
            body, wrap="word", font=self.font, relief="flat", highlightthickness=0,
            yscrollcommand=self._update_scrollbar, state="disabled", background=window.cget("background"),
        )
        self.text.pack(side="left", fill="both", expand=True)
        self.scrollbar.config(command=self.text.yview)
        self.normal_color = self.text.cget("foreground")

        # A read-only text box still needs the focus for selecting and Ctrl+C.
        self.text.bind("<Button-1>", lambda _event: self.text.focus_set())
        window.bind("<Escape>", lambda _event: self.close())
        window.bind("<Control-w>", lambda _event: self.close())
        window.bind("<Control-c>", lambda _event: self._copy(self._selected_text() or self.answer))

    @property
    def is_visible(self):
        return self.window.state() != "withdrawn"

    def show(self, text, title, is_error):
        self.answer = text
        self.window.title(title)
        self.copy_button.config(text="Copy")
        self.text.config(state="normal", foreground="#dc2626" if is_error else self.normal_color)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.config(state="disabled")
        self.text.yview_moveto(0)

        # Measure while invisible: tkinter can only wrap text on a real window.
        self.window.attributes("-alpha", 0.0)
        width, height = self._size_for_text()
        x, y = self._position_near_mouse(width, height)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.attributes("-alpha", 1.0)

        self.window.lift()
        self.window.focus_force()
        self.ui.focus.bring_to_front(self._window_handle())
        self.text.focus_set()

    def close(self):
        if self.is_visible:
            self.window.withdraw()
            self.ui.focus.restore()

    def copy_answer(self):
        """Copy the whole answer (the Copy button)."""
        self._copy(self.answer)

    def _update_scrollbar(self, first, last):
        """Called as the text scrolls. Only show the scrollbar if it's needed."""
        self.scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.scrollbar.pack_forget()
        else:
            self.scrollbar.pack(fill="both", expand=True)

    def _size_for_text(self):
        scale = self.ui.scale
        width = int(WIDTH * scale)
        max_height = min(int(MAX_HEIGHT * scale), self.window.winfo_screenheight() - 120)
        self.window.geometry(f"{width}x{max_height}")
        self.window.deiconify()
        self.window.update()
        counted = self.text.count("1.0", "end", "displaylines")
        lines = counted[0] if isinstance(counted, tuple) else (counted or 1)
        text_height = (int(lines) + 1) * self.font.metrics("linespace")
        extra = self.buttons.winfo_reqheight() + int(3 * MARGIN * scale)
        return width, max(int(MIN_HEIGHT * scale), min(max_height, text_height + extra))

    def _position_near_mouse(self, width, height):
        """Just below the mouse pointer, fully on screen."""
        root = self.ui.root
        mouse_x, mouse_y = root.winfo_pointerxy()
        left, top = root.winfo_vrootx(), root.winfo_vrooty()
        right = left + (root.winfo_vrootwidth() or root.winfo_screenwidth())
        bottom = top + (root.winfo_vrootheight() or root.winfo_screenheight())
        x = min(max(mouse_x - width // 2, left + 8), right - width - 8)
        y = min(max(mouse_y + 16, top + 8), bottom - height - int(100 * self.ui.scale))  # above the taskbar
        return x, y

    def _window_handle(self):
        self.window.update_idletasks()
        return int(self.window.wm_frame(), 16)

    def _selected_text(self):
        try:
            return self.text.get("sel.first", "sel.last")
        except tk.TclError:  # nothing is selected
            return ""

    def _copy(self, text):
        try:
            clipboard.set_clipboard_text(text)
        except clipboard.ClipboardError:
            self.copy_button.config(text="Copy failed")
            return
        self.copy_button.config(text="Copied ✓")
        self.window.after(1500, lambda: self.copy_button.config(text="Copy"))


class WindowsUI:
    def __init__(self):
        # Sharp text on high-resolution screens. Must happen before tkinter starts.
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("ClipAsk")
        self.scale = self.root.winfo_fpixels("1i") / 96
        self._window_icon = ImageTk.PhotoImage(_make_icon(IDLE_COLOR))
        self.root.iconphoto(True, self._window_icon)  # True: for all our windows
        self._tasks = queue.Queue()
        self._dialog_open = False
        self.focus = FocusKeeper()
        self.popup = Popup(self)
        self.assistant = assistant.Assistant(ui=self)
        self._read_menu_facts()
        self._idle_image = _make_icon(IDLE_COLOR)
        self._busy_image = _make_icon(BUSY_COLOR)
        self._is_showing_busy = False
        self.icon = pystray.Icon("ClipAsk", self._idle_image, "ClipAsk", menu=self._build_menu())

    def start(self):
        self.icon.run_detached()  # the tray icon gets its own thread
        self.run_on_main(self.assistant.start)
        self._process_tasks()
        self.root.mainloop()

    # ------------------------------------------------------------------
    # The functions assistant.py uses (see the list in assistant.py)
    # ------------------------------------------------------------------

    def run_on_main(self, function, *args):
        self._tasks.put((function, args))

    def set_status(self, text):
        self.icon.title = f"ClipAsk: {text}" if text else "ClipAsk"
        is_busy = text is not None
        if is_busy != self._is_showing_busy:
            self._is_showing_busy = is_busy
            self.icon.icon = self._busy_image if is_busy else self._idle_image

    def show_popup(self, text, title="ClipAsk", is_error=False):
        self.popup.show(text, title, is_error)

    def prepare_for_typing(self):
        self.popup.close()
        self.focus.restore()

    def ask_for_text(self, title, message, default_text="", secure=False, multiline=False):
        """Show a dialog with a text box. Returns the text, or None for Cancel."""
        if self._dialog_open:
            return None
        self._dialog_open = True
        margin = int(MARGIN * self.scale)
        result = []  # holds the text once Save is clicked

        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.resizable(False, False)
        dialog.attributes("-topmost", True)
        tk.Label(dialog, text=message, justify="left", wraplength=int(440 * self.scale)).pack(
            anchor="w", padx=margin, pady=(margin, 0)
        )
        if multiline:
            box = tk.Text(dialog, width=56, height=6, wrap="word", font=("Segoe UI", 10))
            box.insert("1.0", default_text)

            def read_text():
                return box.get("1.0", "end-1c")
        else:
            box = tk.Entry(dialog, width=56, font=("Segoe UI", 10), show="•" if secure else "")
            box.insert(0, default_text)
            box.selection_range(0, "end")
            read_text = box.get
        box.pack(fill="x", padx=margin, pady=margin)

        def save(_event=None):
            result.append(read_text())
            dialog.destroy()

        buttons = tk.Frame(dialog)
        buttons.pack(fill="x", padx=margin, pady=(0, margin))
        tk.Button(buttons, text="Cancel", width=10, command=dialog.destroy).pack(side="right")
        tk.Button(buttons, text="Save", width=10, command=save).pack(side="right", padx=(0, margin))
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        if not multiline:  # in a multi-line box, Enter starts a new line
            dialog.bind("<Return>", save)

        # Centre it on the screen and bring it to the front.
        dialog.update_idletasks()
        x = (dialog.winfo_screenwidth() - dialog.winfo_reqwidth()) // 2
        y = (dialog.winfo_screenheight() - dialog.winfo_reqheight()) // 3
        dialog.geometry(f"+{x}+{y}")
        dialog.update()
        dialog.lift()
        dialog.focus_force()
        self.focus.bring_to_front(int(dialog.wm_frame(), 16))
        box.focus_set()

        dialog.wait_window()  # the rest of the app keeps running meanwhile
        self._dialog_open = False
        self.focus.restore()
        return result[0] if result else None

    def refresh_menu(self):
        self._read_menu_facts()
        self.icon.update_menu()

    def quit(self):
        self.icon.stop()
        self.root.quit()

    # ------------------------------------------------------------------
    # Main-thread housekeeping
    # ------------------------------------------------------------------

    def _process_tasks(self):
        self.focus.update()
        while True:
            try:
                function, args = self._tasks.get_nowait()
            except queue.Empty:
                break
            try:
                function(*args)
            except Exception:  # one failed task mustn't stop the whole app
                log.exception("Error while running %s", function)
        self.root.after(50, self._process_tasks)

    # ------------------------------------------------------------------
    # Menu
    # ------------------------------------------------------------------

    def _read_menu_facts(self):
        """
        Look up the slower facts now, not each time the menu is drawn:
        whether each key is saved, the backup, and Start at Login.
        """
        brain = self.assistant
        self._saved_keys = {provider: brain.has_api_key(provider) for provider in ai_client.PROVIDERS}
        self._backup_text = brain.backup_label()
        self._starts_at_login = settings.is_start_at_login_enabled()

    def _on_click(self, function, *args):
        """A tray click runs on the tray's thread: pass it to the main thread."""

        def action():
            self.run_on_main(function, *args)

        return action

    def _build_menu(self):
        brain = self.assistant
        current = brain.settings
        Item, Menu = pystray.MenuItem, pystray.Menu

        def ask_text(_item):
            verb = "Stop Typing" if brain.is_typing else "Ask About Clipboard"
            return f"{verb}   ({hotkey.HOTKEY_LABEL})"

        def key_text(provider):
            label = ai_client.PROVIDERS[provider].label
            return lambda _item: f"{label}…" + ("" if self._saved_keys[provider] else "  (not set)")

        output_items = [
            Item(
                assistant.OUTPUT_LABELS[mode],
                self._on_click(brain.choose_output, mode),
                checked=lambda _item, mode=mode: current.output_mode == mode,
                radio=True,
            )
            for mode in settings.OUTPUT_MODES
        ]
        provider_items = [
            Item(
                info.label,
                self._on_click(brain.choose_provider, provider),
                checked=lambda _item, provider=provider: current.provider == provider,
                radio=True,
            )
            for provider, info in ai_client.PROVIDERS.items()
        ]
        key_items = [
            Item(key_text(provider), self._on_click(brain.set_api_key, provider))
            for provider, info in ai_client.PROVIDERS.items()
            if info.needs_key
        ]
        return Menu(
            Item(ask_text, self._on_click(brain.ask_or_stop)),
            Menu.SEPARATOR,
            Item(lambda _item: f"Answer Output: {assistant.OUTPUT_LABELS[current.output_mode]}", Menu(*output_items)),
            Item(lambda _item: f"Typing Speed: {current.typing_wpm} WPM…", self._on_click(brain.change_typing_speed)),
            Menu.SEPARATOR,
            Item(lambda _item: f"Provider: {ai_client.PROVIDERS[current.provider].label}", Menu(*provider_items)),
            Item(lambda _item: f"Model: {current.model}…", self._on_click(brain.change_model)),
            Item(lambda _item: self._backup_text, None, enabled=False),  # greyed out: just information
            Item("API Keys", Menu(*key_items)),
            Item("System Prompt…", self._on_click(brain.edit_system_prompt)),
            Menu.SEPARATOR,
            Item(
                "Start at Login",
                self._on_click(brain.toggle_start_at_login),
                checked=lambda _item: self._starts_at_login,
            ),
            Menu.SEPARATOR,
            Item("Quit ClipAsk", self._on_click(brain.quit)),
        )


def _make_icon(color):
    """Draw the tray icon: a speech bubble in the given colour."""
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 6, 60, 46), radius=12, fill=color)
    draw.polygon([(16, 44), (16, 60), (32, 44)], fill=color)
    for x in (18, 32, 46):  # three dots inside the bubble
        draw.ellipse((x - 4, 22, x + 4, 30), fill="white")
    return image


def run():
    WindowsUI().start()
