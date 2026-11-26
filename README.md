# ClipAsk

A tiny menu-bar (Mac) and tray (Windows) app: copy a question, click where you want the answer, press the shortcut, and ClipAsk types an AI's answer there at the speed you choose. It can show answers in a small floating window instead.

| | Mac | Windows |
|---|---|---|
| **Install** | `curl -sL dhrruwa.github.io/clipask \| sh` | `irm dhrruwa.github.io/clipask/win \| iex` |
| **Shortcut** | **⌃⌥A** (Control + Option + A) | **Ctrl + Alt + A** |
| **Where it lives** | The menu bar. The title shows **Thinking…**, then **Typing… 0:48**. | A tray icon near the clock. It turns orange while busy; hover over it to see the status. |
| **API keys are stored in** | macOS Keychain | Windows Credential Manager |

- Press the shortcut again to stop typing.
- Works with **Google Gemini** and **Groq** (both have free tiers), **OpenAI** and **Anthropic (Claude)** (paid), or fully offline with **Ollama** (free, no API key). You choose in the menu.
- If the chosen service is overloaded, ClipAsk automatically asks the other free one (Gemini ↔ Groq), as long as you've saved a key for it.
- API keys are never stored in a plain file.
- Errors always appear in a small floating window, never typed into your document. The window scrolls if the text is long. **Esc** closes it; the **Copy** button or the copy shortcut copies it.

## Quick start: one command on any Mac

On each Mac you use, open **Terminal** and paste:

```bash
curl -sL dhrruwa.github.io/clipask | sh
```

`curl` downloads the installer and `| sh` runs it. If that address ever doesn't work, the long form does the same:
`curl -fsSL https://raw.githubusercontent.com/dhrruwa/clipask/main/install.sh | bash`

This downloads ClipAsk into `~/.clipask` and installs what it needs (about a minute the first time). If this Mac has no API key saved yet, it asks you to paste one; what you paste stays hidden and is saved in this Mac's Keychain. It then starts ClipAsk and adds a short **`clipask`** command.

Once per Mac, after the first run:

1. **System Settings → Privacy & Security → Input Monitoring**: turn on **Terminal**. Do the same under **Accessibility**.
2. Open a new Terminal window and type `clipask` to restart ClipAsk with the permissions.
3. If you skipped the API key, click **ClipAsk** in the menu bar → **API Keys** → **Google Gemini…** and paste it there.

Each Mac keeps its own copy of the key in its own Keychain, so you paste it once per Mac. A handy place to keep the key is Apple's **Passwords** app, which syncs it across your Macs through iCloud. Never put the key in the GitHub repo: it's public.

From then on, typing **`clipask`** in any new Terminal window updates ClipAsk from GitHub and (re)starts it. Without internet it skips the update and starts the version it has.

- ClipAsk keeps running after you close Terminal.
- Only one ClipAsk runs at a time: starting it again replaces the running copy, so answers are never typed twice.
- Messages and errors go to `~/Library/Logs/ClipAsk.log`.

The rest of this README covers the same setup step by step, and how to build a standalone `ClipAsk.app`.

## Quick start: one command on Windows

Open **PowerShell** (press the Windows key, type `PowerShell`, press Enter) and paste:

```powershell
irm dhrruwa.github.io/clipask/win | iex
```

`irm` downloads the installer and `| iex` runs it. If that address ever doesn't work, the long form does the same:
`irm https://raw.githubusercontent.com/dhrruwa/clipask/main/install.ps1 | iex`

This installs Python if the PC doesn't have it (with `winget`), downloads ClipAsk into `%USERPROFILE%\.clipask`, and installs what it needs. If this PC has no API key saved yet, it asks you to paste one (right-click pastes in PowerShell). What you paste stays hidden and is saved in the Windows Credential Manager. It then starts ClipAsk and adds a short **`clipask`** command. Windows needs no special permissions.

ClipAsk's icon, a blue speech bubble, appears near the clock. If you can't see it, click the small **^** arrow there; you can drag the icon out so it's always visible. **Right-click** it for the menu.

To use it: copy a question, click where you want the answer, and press **Ctrl + Alt + A**.

From then on, typing **`clipask`** in any new PowerShell or Command Prompt window updates ClipAsk from GitHub and (re)starts it.

Things that are different on Windows:

- **Status:** the icon turns orange while ClipAsk is thinking or typing. Hover over it to see **Thinking…** or the time left.
- **Copying on an iPhone doesn't reach Windows.** Apple's Universal Clipboard only works between Apple devices, so copy the question on the PC.
- **It can't type into a window running as Administrator,** because of a Windows security rule. It won't show an error; nothing appears in that window.
- **Ctrl + Alt + A may clash on some keyboards.** On some non-US layouts, Ctrl + Alt acts like AltGr and types special letters. To change the shortcut, see Troubleshooting.
- **Antivirus:** a program that watches for a shortcut and types can look suspicious to antivirus tools. Running it the way the installer does usually avoids this, but if your antivirus objects, allow `.clipask\.venv\Scripts\pythonw.exe`.
- **Start at Login** works right away from the menu, with no extra permission steps.
- Messages and errors go to `%APPDATA%\ClipAsk\ClipAsk.log`. Settings are in `%APPDATA%\ClipAsk\settings.json`.

To make a single `ClipAsk.exe`, run this in the `.clipask` folder (it has to be built on Windows):

```powershell
.venv\Scripts\pip install pyinstaller
.venv\Scripts\pyinstaller --noconsole --onefile --name ClipAsk --hidden-import pystray._win32 --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 --hidden-import keyring.backends.Windows app.py
```

## Fully offline, with no API key (Ollama)

ClipAsk can use an AI that runs on your own computer, through the free **Ollama** app. Then no API key is needed, nothing goes over the internet, and your questions never leave the computer. That makes it the right choice for confidential work.

1. Install Ollama from <https://ollama.com/download> and open it once (on a Mac its icon appears in the menu bar).
2. Download the AI model, once (about 5 GB). In Terminal or PowerShell:
   ```
   ollama pull qwen2.5-coder:7b
   ```
3. In ClipAsk's menu, choose **Provider → Offline (Ollama)**.

That's all; use ClipAsk as usual. Things to know:

- **Quality and speed depend on your computer.** `qwen2.5-coder:7b` is good at everyday code and runs well on a Mac with 16 GB of memory. On a stronger machine, `qwen2.5-coder:14b` gives better answers (download it, then set it with **Model…**). The first answer after a break takes longer while the model loads, so ClipAsk waits up to 2 minutes for it.
- **No backup.** In offline mode ClipAsk never falls back to Gemini or Groq, even if you've saved their keys, so nothing leaves your computer.
- **Ollama must be running.** If it isn't, ClipAsk tells you so instead of answering.

## What's in the folder

| File | What it does |
|---|---|
| `app.py` | The program you start. It picks the Mac or Windows version. |
| `assistant.py` | The shared brain: asking the AI, the backup, typing, and changing settings. Start reading here. |
| `mac_ui.py` | The Mac menu-bar item, menu and dialogs (using `rumps`). |
| `popup.py` | The Mac floating window (Copy / Close buttons, scrolling, Esc to close). |
| `windows_ui.py` | The Windows tray icon and menu (using `pystray`), floating window and dialogs (using `tkinter`). |
| `hotkey.py` | Watches the keyboard for the shortcut using `pynput`. |
| `clipboard.py` | Reads and writes the clipboard. |
| `ai_client.py` | Sends the question to the AI services and turns errors into readable messages. |
| `typist.py` | Types the answer into the app you're using, at the chosen words-per-minute speed, using `pynput`. |
| `settings.py` | Saves your settings, keeps API keys in the system's password store, and handles Start at Login. |
| `single_copy.py` | Runs ClipAsk in the background, and makes sure only one copy runs. |
| `setup.py` | Instructions for `py2app` to build `ClipAsk.app`. |
| `install.sh`, `install.ps1` | The one-command installers for Mac and Windows. |
| `docs/` | The short starter scripts served at `dhrruwa.github.io/clipask` (GitHub Pages). They just run the installers. |
| `tests/windows_smoke.py` | Tests the Windows version on a real Windows machine, through GitHub Actions (`.github/workflows/windows.yml`). |

Every module starts with a plain-English explanation of how it works.

The sections below cover the Mac version step by step.

## 1. Set up and run

You need macOS 11 or newer and Python 3.9 or newer. Macs with the Xcode Command Line Tools already have Python 3.9; check with:

```bash
python3 --version
```

If that fails, run `xcode-select --install`, or install Python from [python.org](https://www.python.org/downloads/macos/).

Then, in Terminal:

```bash
cd ~/Documents/clipask              # the folder with app.py in it
python3 -m venv .venv               # create a private Python environment for ClipAsk
source .venv/bin/activate           # switch to it (do this again in each new Terminal window)
pip install --upgrade pip           # the pip that comes with macOS is too old (see below)
pip install -r requirements.txt     # install rumps, pynput, keyring, requests, PyObjC
python app.py                       # start ClipAsk
```

**ClipAsk** now appears in the menu bar. Keep the Terminal window open while it runs, or see section 4 to make a real app.

Don't skip `pip install --upgrade pip`. The pip that comes with Apple's Python can't find the ready-made PyObjC packages for newer macOS versions, so it tries to compile them and fails with a long `Building wheel for pyobjc-core … error`.

With Apple's built-in Python 3.9 you'll see a `NotOpenSSLWarning` line in Terminal. It's harmless. A python.org Python doesn't show it.

## 2. Give ClipAsk keyboard permission

On first start, ClipAsk checks whether macOS lets it see the shortcut. If not, it shows a window explaining what to do, and macOS may show its own prompt too.

Open **System Settings → Privacy & Security** and turn ClipAsk on in both of these lists:

| Permission | Why ClipAsk needs it |
|---|---|
| **Input Monitoring** | A global shortcut works by watching key presses while *other* apps are in front. Since macOS 10.15, reading key presses meant for other apps requires this permission. Without it, macOS silently hides every key press from ClipAsk and ⌃⌥A does nothing. |
| **Accessibility** | Needed for ClipAsk to **type** the answer. macOS only lets apps press keys in other apps if they have this permission; otherwise it silently throws the key presses away. Without it, ClipAsk shows an explanation instead of typing. It also helps keyboard listening on some macOS versions. |

Things that commonly go wrong:

- **Which app to turn on.** When you run `python app.py`, macOS gives the permission to the app you typed it in (**Terminal**, **iTerm**, or **Visual Studio Code**), not to "ClipAsk". Turn on that app. When you run the packaged `ClipAsk.app`, turn on **ClipAsk**.
- **Restart after granting.** macOS applies the change only to newly started programs. Quit ClipAsk from its menu and start it again.
- **After rebuilding the .app**, macOS may treat it as a new app. If the shortcut stops working, select ClipAsk in both lists, remove it with **–**, then add it again with **+**.

ClipAsk sees every key press, because that's the only way a global shortcut can work, but it ignores all of them except ⌃⌥A. It never stores or sends what you type. The only keys it presses are the ones that type the answer. It never copies anything for you: you copy the question yourself.

## 3. Add your API key and try it

1. Click **ClipAsk** in the menu bar → **Provider** → choose Gemini, Groq, OpenAI or Anthropic.
2. Click **API Keys** → that provider, and paste your key with ⌘V. Get a key here:
   - OpenAI: <https://platform.openai.com/api-keys>
   - Anthropic: <https://console.anthropic.com/settings/keys>
   - Gemini (free): <https://aistudio.google.com/apikey>
   - Groq (free): <https://console.groq.com/keys>
3. Select a question anywhere and press **⌘C**. Text copied on your iPhone works too, through Apple's Universal Clipboard.
4. Click where you want the answer, for example an empty note or document.
5. Press **⌃⌥A** and take your hands off the keyboard.

The menu bar shows **Thinking…**, then **Typing… 0:48** while the answer is typed in. Press **⌃⌥A** again to stop early. You can also use the first item in the menu (**Ask About Clipboard** / **Stop Typing**) instead of the shortcut.

### Things to know about typing

- **The text goes wherever the cursor is.** If you click another window while ClipAsk is typing, the rest of the answer goes there.
- **Holding ⌘, ⌃, ⌥ or ⇧ pauses typing.** Otherwise a held key would turn typed letters into shortcuts (for example ⌘ + a typed "q" would quit the app). Let go and it continues.
- **It's slow on purpose.** At 25 WPM a 100-word answer takes about 4 minutes. The menu bar shows the time left. Change the speed in **Typing Speed…**.
- **Line breaks press Return.** In a spreadsheet, each line goes into the next cell down.
- **Code editors may add extra characters.** Editors like VS Code and Xcode add their own indentation and closing brackets as you type, so typed code can end up with extra spaces or doubled `}`. Type into a plain editor such as TextEdit or Notes, or turn off auto-indent and auto-closing brackets in the editor.
- **Code questions get only the code.** The default system prompt asks the AI to put code in a ``` block with no explanation. If the answer contains such a block, only the code inside it is typed; any sentences around it are left out.
- **Prefer a window?** Choose **Answer Output → Show in Popup**.

### Menu settings

| Menu item | What it does |
|---|---|
| **Ask About Clipboard / Stop Typing** | Same as pressing ⌃⌥A. |
| **Answer Output** | **Type It Out** (default) types the answer where your cursor is. **Show in Popup** shows it in the floating window. |
| **Typing Speed: … WPM** | How fast answers are typed, in words per minute (5 to 300). Default 25. |
| **Provider** | Which AI service to use. Each provider has its own saved key and model. |
| **Model: …** | The model name. Defaults: `gpt-5.4-mini` (OpenAI), `claude-sonnet-5-5` (Anthropic), `gemini-3.6-flash` (Gemini), `openai/gpt-oss-120b` (Groq). Model names change over time; if you get a "model wasn't found" error, look up a current name on the provider's website and type it here. Leave it empty to return to the default. |
| **Backup If Busy: …** | Information only. Shows which free provider ClipAsk asks instead when the chosen one is overloaded (see below). |
| **API Keys** | Save or replace the key for any provider. Each shows "(not set)" until a key is saved; the dialog shows the last 4 characters of a saved key so you can tell which one it is. |
| **System Prompt…** | Optional instructions sent with every question. The default asks for short plain-text answers (so no Markdown symbols like `**` get typed), and for code questions, only the code. Clear it to send none. Option+Return adds a new line. |
| **Start at Login** | Starts ClipAsk automatically when you log in (see below). |
| **Quit ClipAsk** | Stops the app. |

### What happens when something goes wrong

Every problem is shown in the popup in red, never typed into your document, instead of crashing or doing nothing:

- **Empty clipboard**, or the clipboard holds an image instead of text
- **No API key** saved for the current provider
- **Network failure** (no internet, or the service can't be reached)
- **Timeout**: no answer within 20 seconds
- **API errors**: wrong key, unknown model, out of credit or rate-limited, service down. The provider's own error message is shown under "Details".

When a provider replies that it's overloaded ("high demand", HTTP 503), ClipAsk waits and tries again twice (after 1 and 3 seconds) before showing the error. These overloads often hit one model at a time, so if the error keeps coming back, choose a different model in the menu.

**Backup provider.** If the chosen provider is still overloaded after those retries, rate-limits you (HTTP 429), or takes longer than 20 seconds, ClipAsk asks a backup instead: Groq when you use Gemini, Gemini when you use Groq. While it does, the menu bar shows **Thinking… (Groq)**. Only these two free providers are used as backups, and only if their key is saved (**API Keys** in the menu). A wrong key or model name doesn't trigger the backup, so you still see those mistakes.

### Where things are saved

| What | Where |
|---|---|
| API keys | macOS Keychain. Open **Keychain Access** and search "ClipAsk". |
| Provider, models, system prompt, output, typing speed | `~/Library/Application Support/ClipAsk/settings.json` |
| Start at Login | `~/Library/LaunchAgents/com.clipask.app.plist` (exists only while the option is on) |
| Log when started at login | `~/Library/Logs/ClipAsk.log` |

**Start at Login** writes a small "LaunchAgent" file that tells macOS what to run when you log in. Turn it on from the packaged `ClipAsk.app` (section 4), not while testing with `python app.py`. A script started at login doesn't run inside Terminal, so the permission you gave Terminal doesn't apply: macOS asks for permission for "Python" instead, and the shortcut won't work until you grant that too. If you move the app, turn the option off and on again. macOS may show a "Background Items Added" notice; that's expected.

## 4. Package it as ClipAsk.app (py2app)

A packaged app contains Python and all the libraries. It runs without Terminal, can live in your Applications folder and has no Dock icon.

```bash
cd ~/Documents/clipask
source .venv/bin/activate
pip install py2app
python setup.py py2app
```

This takes a minute and creates `dist/ClipAsk.app` (about 30 MB). Then:

1. Drag `dist/ClipAsk.app` into **Applications** and double-click it.
2. Quit any copy you're running with `python app.py` first, so you don't get two.
3. Grant the permissions from section 2, this time to **ClipAsk**, and restart it.
4. Your API keys and settings carry over, because they're stored per user, not inside the app. macOS may ask once whether ClipAsk can use its Keychain item; click **Always Allow**.
5. Turn **Start at Login** on from the app's menu, so it points to the app instead of the script.

Tips:

- `python setup.py py2app -A` builds a quick "alias" version that uses your source files directly. It's handy for testing, but it only works on your Mac.
- Delete the `build` and `dist` folders before rebuilding if something seems stale.
- The app isn't code-signed. It runs fine on the Mac that built it. On another Mac, macOS will block the first launch: right-click the app → **Open**, or go to **System Settings → Privacy & Security → Open Anyway**.

## Troubleshooting

- **Installer error mentioning `ensurepip`.** An older installer used whichever Python came first on the Mac (for example Homebrew's), and some of those can't set up pip. Run the install command again: it now uses Apple's own Python and replaces the unfinished environment automatically.
- **⌃⌥A does nothing.** Check section 2 (right app, both permissions, restart). Use **Ask About Clipboard** in the menu to test everything else.
- **"ClipAsk can't type for you yet".** Turn on the Accessibility permission (section 2) and restart ClipAsk.
- **It answered the wrong text.** ClipAsk answers whatever you copied last. Copying anything else in between (even an error message) replaces your question.
- **"The model … wasn't found".** Change the model name in the menu.
- **"didn't answer within 20 seconds".** Try a shorter question or a faster model. To change the limit, edit `TIMEOUT_SECONDS` in `ai_client.py`.
- **Different shortcut.** Edit `_HOTKEY_MODIFIERS` and `_KEY_CODE_A` in `hotkey.py`, plus `HOTKEY_LABEL` for the menu text.
- **ClipAsk won't start on Windows.** Look in `%APPDATA%\ClipAsk\ClipAsk.log` for the reason.

## Privacy

When you press ⌃⌥A, the text on your clipboard is sent to the provider you chose. Nothing is sent at any other time. Don't press it while a password or other secret is on your clipboard.

## Uninstall

1. Quit ClipAsk and turn off **Start at Login** first, or delete `~/Library/LaunchAgents/com.clipask.app.plist`.
2. Delete `ClipAsk.app` and `~/Library/Application Support/ClipAsk`. If you used the one-command install, also delete the `~/.clipask` folder and the ClipAsk lines at the end of `~/.zshrc`.
3. Remove the "ClipAsk" items in **Keychain Access**.
4. Remove ClipAsk from the Input Monitoring and Accessibility lists.

On Windows: quit ClipAsk, turn off **Start at Login**, then delete the `%USERPROFILE%\.clipask` and `%APPDATA%\ClipAsk` folders. In **Credential Manager**, remove the ClipAsk entries under Windows Credentials.
