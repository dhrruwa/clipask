"""
single_copy.py - running ClipAsk in the background, and only once.

What this module does, in simple words:
    start_in_background() starts a separate ClipAsk that keeps running after
    you close the Terminal or PowerShell window.

    become_the_only_copy() makes sure only one ClipAsk runs at a time, since
    two copies would both type every answer. If another copy is already
    running, it stops that one: the newest copy wins, so starting ClipAsk
    again also restarts it with the latest code.

How a copy knows another one is running:
    The running copy holds a "lock" that the system releases automatically
    when that copy ends, even if it crashed. On a Mac the lock is on the
    file below; on Windows it's a named "mutex". The running copy writes its
    process ID (PID) in the file, so a new copy knows who to stop.
"""

import logging
import os
import signal
import subprocess
import sys
import time

import settings

IS_WINDOWS = sys.platform == "win32"
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes
else:
    import fcntl

log = logging.getLogger("clipask")

PID_FILE = os.path.join(settings.SUPPORT_FOLDER, "clipask.pid")
APP_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")


def start_in_background():
    """Start a ClipAsk that outlives this window, then return straight away."""
    os.makedirs(os.path.dirname(settings.LOG_FILE), exist_ok=True)
    if IS_WINDOWS:
        # pythonw.exe is Python without a console window. It writes its own
        # log (see app.py), because it has nowhere else to print.
        subprocess.Popen(
            [os.path.join(os.path.dirname(sys.executable), "pythonw.exe"), APP_SCRIPT],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        print(f"ClipAsk is starting. Look for its icon near the clock. Its log is {settings.LOG_FILE}")
        return
    # start_new_session=True detaches it from the Terminal window, so closing
    # the window doesn't stop it.
    with open(settings.LOG_FILE, "a") as log_file:
        subprocess.Popen(
            [sys.executable, APP_SCRIPT],
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=log_file,
            start_new_session=True,
        )
    print(f"ClipAsk is starting in the menu bar. Its log is {settings.LOG_FILE}")


def become_the_only_copy():
    """
    Take the lock, stopping any copy that holds it. Returns an object that
    must stay alive, because it keeps the lock.
    """
    os.makedirs(settings.SUPPORT_FOLDER, exist_ok=True)
    asked_to_stop = False
    for _ in range(50):  # try for up to 5 seconds
        lock = _try_to_lock()
        if lock is not None:
            with open(PID_FILE, "w") as pid_file:
                pid_file.write(str(os.getpid()))
            return lock
        if not asked_to_stop:
            asked_to_stop = _stop_other_copy()
        time.sleep(0.1)
    sys.exit("Another ClipAsk is running and couldn't be stopped. Quit it from its menu and try again.")


def _stop_other_copy():
    """Stop the copy named in PID_FILE. Returns True if the file named one."""
    try:
        with open(PID_FILE) as pid_file:
            other_pid = pid_file.read().strip()
    except OSError:
        return False
    if not other_pid.isdigit():
        return False
    log.info("Stopping the ClipAsk that was already running (PID %s)", other_pid)
    try:
        os.kill(int(other_pid), signal.SIGTERM)
    except OSError:  # it has already gone
        pass
    return True


def _try_to_lock():
    """Returns something holding the lock, or None if another copy has it."""
    if IS_WINDOWS:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.CreateMutexW(None, False, "Local\\ClipAsk")
        ERROR_ALREADY_EXISTS = 183
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return None
        return handle

    lock_file = open(PID_FILE, "a+")  # "a+" creates it if needed, without erasing it
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock_file
    except BlockingIOError:
        lock_file.close()
        return None
