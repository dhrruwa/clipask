# install.ps1 - installs (or updates) ClipAsk on this Windows PC and starts it.
#
# First time on a PC, paste this into PowerShell:
#
#     irm dhrruwa.github.io/clipask/win | iex
#
# (That short address is a GitHub Pages site that runs this file; see
# docs/win/index.html. The long form also works:
#     irm https://raw.githubusercontent.com/dhrruwa/clipask/main/install.ps1 | iex )
#
# For a fully offline setup (no API key: the AI runs on this PC), use:
#
#     irm dhrruwa.github.io/clipask/win-offline | iex
#
# That also installs the free Ollama app and its AI model (about 5 GB), and
# switches ClipAsk to offline mode. (It runs this file with CLIPASK_OFFLINE=1.)
#
# After that, open a new window and just type:  clipask
#
# What it does, step by step:
#   1. Finds Python 3.9 or newer, or installs it with winget.
#   2. Downloads ClipAsk from GitHub into %USERPROFILE%\.clipask, or updates
#      it if it's already there. (No internet? It keeps the version it has.)
#   3. Creates ClipAsk's private Python environment and installs its
#      libraries. This only happens the first time or when they change.
#   Offline setup only: installs Ollama, downloads its AI model and
#      switches ClipAsk to offline mode.
#   4. Adds the short `clipask` command (once).
#   5. Asks for your API key if this PC doesn't have one saved yet, and
#      saves it in the Windows Credential Manager.
#   6. Starts ClipAsk in the background, so it keeps running after you close
#      this window. A copy that's already running is stopped first.
#
# Settings: CLIPASK_OFFLINE=1 (offline setup, see above), CLIPASK_MODEL (which
# offline model). For testing: CLIPASK_DIR (install folder), CLIPASK_ZIP (where
# to download from), CLIPASK_NO_START=1 (set up but don't start).
#
# Everything is inside a function, and errors use `throw` rather than `exit`,
# because with `irm ... | iex` an `exit` would close your PowerShell window.

function Write-Step($Text) { Write-Host "==> $Text" -ForegroundColor Cyan }

# Runs a command quietly and returns its output, or $null if it failed.
function Invoke-Quietly($Program, [string[]]$Arguments) {
    $ErrorActionPreference = "Continue"
    try {
        $output = & $Program @Arguments 2>$null
        if ($LASTEXITCODE -eq 0) { return $output }
    } catch { }
    return $null
}

# Returns the path of a usable Python, or $null. A usable one is new enough
# and has tkinter. The fake `python` that opens the Microsoft Store fails here.
function Find-Python {
    $check = "import sys, venv, tkinter; assert sys.version_info >= (3, 9); print(sys.executable)"
    $candidates = @(
        @{ Program = "py"; Arguments = @("-3", "-c", $check) },
        @{ Program = "python"; Arguments = @("-c", $check) },
        @{ Program = "python3"; Arguments = @("-c", $check) }
    )
    $folders = @("$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles")
    foreach ($folder in $folders) {
        if (Test-Path $folder) {
            foreach ($found in Get-ChildItem $folder -Directory -Filter "Python3*" | Sort-Object Name -Descending) {
                $candidates += @{ Program = (Join-Path $found.FullName "python.exe"); Arguments = @("-c", $check) }
            }
        }
    }
    foreach ($candidate in $candidates) {
        if ((Test-Path $candidate.Program) -or (Get-Command $candidate.Program -ErrorAction SilentlyContinue)) {
            $output = Invoke-Quietly $candidate.Program $candidate.Arguments
            if ($output) { return ($output | Select-Object -Last 1).Trim() }
        }
    }
    return $null
}

# Stops the running ClipAsk. Needed before updating libraries, because
# Windows won't replace files that a running program is using.
function Stop-ClipAsk {
    $pidFile = Join-Path $env:APPDATA "ClipAsk\clipask.pid"
    if (Test-Path $pidFile) {
        $id = (Get-Content $pidFile -Raw).Trim()
        $process = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($process -and $process.ProcessName -like "python*") {
            Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 1
        }
    }
}

# Ollama's own `ollama` command, or $null if Ollama isn't installed.
function Find-Ollama {
    $command = Get-Command ollama -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $path = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $path) { return $path }
    return $null
}

# Ollama answers on this PC at localhost:11434 once it's running.
function Test-OllamaRunning {
    try {
        Invoke-RestMethod -Uri "http://localhost:11434/api/version" -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return $false
    }
}

# Offline setup: Ollama, its AI model, and ClipAsk's offline mode.
function Install-OfflineAI($VenvPython, $Model) {
    # The model needs about 5 GB of disk space.
    $drive = (Get-Item $env:USERPROFILE).PSDrive
    $freeGb = [math]::Floor($drive.Free / 1GB)
    if ($freeGb -lt 6) { throw "The offline AI needs about 6 GB of free disk space; this PC has $freeGb GB." }

    $ollama = Find-Ollama
    if (-not $ollama) {
        Write-Step "Installing Ollama (the free app that runs AI on this PC)"
        $setup = Join-Path $env:TEMP "OllamaSetup.exe"
        Invoke-WebRequest -Uri "https://ollama.com/download/OllamaSetup.exe" -OutFile $setup -UseBasicParsing
        Write-Host ("    Downloaded the installer ({0:N0} MB). Checking its signature." -f ((Get-Item $setup).Length / 1MB))
        # Only run it if it's really Ollama's installer, with a valid digital signature.
        $signature = Get-AuthenticodeSignature $setup
        if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notlike "*Ollama*") {
            throw "The downloaded Ollama installer failed the signature check, so it wasn't run."
        }
        # Wait for the installer only. (Start-Process -Wait would also wait for
        # the Ollama app the installer starts at the end, which keeps running.)
        $installer = Start-Process -FilePath $setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -PassThru
        if (-not $installer.WaitForExit(600000)) { throw "Installing Ollama took more than 10 minutes. Try again, or install it from https://ollama.com/download." }
        Write-Host "    Ollama is installed."
        $ollama = Find-Ollama
        if (-not $ollama) { throw "Ollama was installed, but ClipAsk can't find it yet. Close this window, open a new one, and run this command again." }
    }

    if (-not (Test-OllamaRunning)) {
        Write-Step "Starting Ollama"
        $trayApp = Join-Path (Split-Path $ollama) "ollama app.exe"
        if (Test-Path $trayApp) {
            Start-Process -FilePath $trayApp
        } else {
            Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden
        }
        foreach ($second in 1..60) {
            if (Test-OllamaRunning) { break }
            Start-Sleep -Seconds 1
        }
        if (-not (Test-OllamaRunning)) { throw "Ollama didn't start. Open the Ollama app, then run this command again." }
    }

    $downloaded = (Invoke-Quietly $ollama @("list")) | ForEach-Object { ($_ -split "\s+")[0] }
    if ($downloaded -contains $Model) {
        Write-Host "    The offline AI model ($Model) is already downloaded."
    } else {
        Write-Step "Downloading the offline AI model $Model (about 5 GB, this takes a while)"
        & $ollama pull $Model
        if ($LASTEXITCODE -ne 0) { throw "Couldn't download the AI model. Run this command again to continue where it stopped." }
    }
    & $VenvPython app.py --use-offline $Model
}

function Install-ClipAsk {
    $ErrorActionPreference = "Stop"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = "SilentlyContinue"  # makes downloads much faster

    $installDir = if ($env:CLIPASK_DIR) { $env:CLIPASK_DIR } else { Join-Path $env:USERPROFILE ".clipask" }
    $zipUrl = if ($env:CLIPASK_ZIP) { $env:CLIPASK_ZIP } else { "https://github.com/dhrruwa/clipask/archive/refs/heads/main.zip" }

    # 1. Python.
    $python = Find-Python
    if (-not $python) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
            throw "Python isn't installed. Install it from https://www.python.org/downloads/windows/ and run this command again."
        }
        Write-Step "Installing Python (this takes a few minutes)"
        & winget install --id Python.Python.3.12 --exact --scope user --silent --accept-package-agreements --accept-source-agreements
        $python = Find-Python
        if (-not $python) {
            throw "Python was installed, but ClipAsk can't find it yet. Close this window, open a new one, and run this command again."
        }
    }

    # 2. Download or update ClipAsk. No git needed: GitHub offers a zip file.
    $hadClipAsk = Test-Path (Join-Path $installDir "app.py")
    if ($hadClipAsk) { Write-Step "Updating ClipAsk in $installDir" } else { Write-Step "Downloading ClipAsk to $installDir" }
    $zipFile = Join-Path $env:TEMP "clipask-download.zip"
    $unzipped = Join-Path $env:TEMP "clipask-download"
    try {
        Invoke-WebRequest -Uri $zipUrl -OutFile $zipFile -UseBasicParsing
        if (Test-Path $unzipped) { Remove-Item $unzipped -Recurse -Force }
        Expand-Archive -Path $zipFile -DestinationPath $unzipped -Force
        $source = Get-ChildItem $unzipped -Directory | Select-Object -First 1
        New-Item -ItemType Directory -Force -Path $installDir | Out-Null
        Copy-Item -Path (Join-Path $source.FullName "*") -Destination $installDir -Recurse -Force
    } catch {
        if (-not $hadClipAsk) { throw "Couldn't download ClipAsk. Check your internet connection and try again." }
        Write-Host "    Couldn't update (offline?). Using the version already installed."
    }
    Set-Location $installDir

    # 3. Python environment and libraries. An earlier failed attempt can
    # leave an unfinished environment, so check that its pip works.
    $venvPython = Join-Path $installDir ".venv\Scripts\python.exe"
    if ((Test-Path ".venv") -and -not (Invoke-Quietly $venvPython @("-m", "pip", "--version"))) {
        Write-Step "Removing an unfinished Python environment from an earlier attempt"
        Stop-ClipAsk
        Remove-Item ".venv" -Recurse -Force
    }
    if (-not (Test-Path ".venv")) {
        Write-Step "Creating ClipAsk's Python environment"
        & $python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Couldn't create a Python environment with $python." }
    }
    # A copy of requirements.txt is kept in .venv after installing, so we
    # only run pip again when the list of libraries has changed.
    $installedList = ".venv\installed-requirements.txt"
    $isUpToDate = (Test-Path $installedList) -and ((Get-Content $installedList -Raw) -eq (Get-Content "requirements.txt" -Raw))
    if (-not $isUpToDate) {
        Write-Step "Installing libraries (the first time takes a minute or two)"
        Stop-ClipAsk
        & $venvPython -m pip install --quiet --upgrade pip
        if ($LASTEXITCODE -ne 0) { throw "Couldn't update pip." }
        & $venvPython -m pip install --quiet -r requirements.txt
        if ($LASTEXITCODE -ne 0) { throw "Couldn't install ClipAsk's libraries." }
        Copy-Item "requirements.txt" $installedList -Force
    }

    if ($env:CLIPASK_OFFLINE -eq "1") {
        $model = if ($env:CLIPASK_MODEL) { $env:CLIPASK_MODEL } else { "qwen2.5-coder:7b" }
        Install-OfflineAI $venvPython $model
    }

    # 4. The `clipask` command: a small file in a folder on your PATH.
    $binDir = Join-Path $installDir "bin"
    New-Item -ItemType Directory -Force -Path $binDir | Out-Null
    $launcher = "@echo off`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"$installDir\install.ps1`"`r`n"
    Set-Content -Path (Join-Path $binDir "clipask.cmd") -Value $launcher -Encoding ASCII -NoNewline
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $userPath) { $userPath = "" }
    if (($userPath -split ";") -notcontains $binDir) {
        Write-Step "Adding the 'clipask' command"
        [Environment]::SetEnvironmentVariable("Path", ($userPath.TrimEnd(";") + ";" + $binDir).TrimStart(";"), "User")
    }

    # 5. API key: asked for once per PC, if none is saved yet. Skipped when
    # nobody is at the keyboard (e.g. in automated tests).
    if ([Environment]::UserInteractive -and -not [Console]::IsInputRedirected) {
        & $venvPython app.py --ask-api-key
    }

    # 6. Start it.
    if ($env:CLIPASK_NO_START -eq "1") {
        Write-Step "Set up finished (not starting, because CLIPASK_NO_START=1)"
        return
    }
    Write-Step "Starting ClipAsk"
    & $venvPython app.py --background
    if ($LASTEXITCODE -ne 0) { throw "Couldn't start ClipAsk." }

    Write-Host ""
    Write-Host "ClipAsk is running. Its icon is near the clock. If you can't see it, click the small ^ arrow there."
    Write-Host "Right-click the icon for its menu."
    Write-Host ""
    Write-Host "To use it: copy a question, click where you want the answer, and press Ctrl+Alt+A."
    Write-Host ""
    Write-Host "From now on, type  clipask  in any new window to update and restart it."
}

try {
    Install-ClipAsk
} catch {
    Write-Host "ClipAsk: $($_.Exception.Message)" -ForegroundColor Red
    # Run from a file (not `irm | iex`): report the failure to whoever ran it.
    if ($PSCommandPath) { exit 1 }
}
