"""Freeze / hide / restore a launched game (and everything it spawned).

Pausing = hide the game's windows, then suspend its whole process tree.
Resuming = un-suspend the tree, then show the windows and bring them forward.

Process suspension uses ``psutil`` (``pip install psutil``). Window hiding and
focus handling are Windows-only and are skipped elsewhere.
"""

import ctypes
import os
import subprocess
import time
from ctypes import wintypes

try:
    import psutil
except ImportError:  # reported with a friendly message the first time it is needed
    psutil = None

IS_WINDOWS = os.name == "nt"

SW_HIDE = 0
SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9

if IS_WINDOWS:
    user32 = ctypes.windll.user32
    _EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.keybd_event.argtypes = [
        wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t
    ]
    user32.PostMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    ]

WM_CLOSE = 0x0010


def _require_psutil() -> None:
    if psutil is None:
        raise RuntimeError(
            "Pausing games needs the 'psutil' package. Install it with:  pip install psutil"
        )


def process_tree(pid: int) -> list:
    """The game's process plus every child it has started."""
    _require_psutil()
    try:
        root = psutil.Process(pid)
        return [root, *root.children(recursive=True)]
    except psutil.NoSuchProcess as error:
        raise RuntimeError("The game is no longer running.") from error


def suspend_processes(processes: list) -> list:
    """Suspend each process. All-or-nothing: on failure everything is resumed."""
    _require_psutil()
    suspended = []
    try:
        for process in processes:
            try:
                process.suspend()
            except psutil.NoSuchProcess:
                continue
            suspended.append(process)
    except psutil.AccessDenied as error:
        resume_processes(suspended)
        raise RuntimeError("Windows refused to pause the game (access denied).") from error
    except psutil.Error as error:
        resume_processes(suspended)
        raise RuntimeError(f"Could not pause the game: {error}") from error
    return suspended


def resume_processes(processes: list) -> None:
    if psutil is None:
        return
    for process in processes:
        try:
            process.resume()
        except psutil.Error:
            pass  # already gone


def terminate_tree(process: subprocess.Popen, frozen=(), windows=()) -> None:
    """Close a game and everything it started.

    A frozen game is resumed first. On Windows the game's windows are asked to close
    (so emulators can flush saves) before anything is terminated; whatever is still
    alive after a short grace period is terminated, then killed.
    """
    resume_processes(list(frozen))
    processes: list = []
    if psutil is not None:
        try:
            root = psutil.Process(process.pid)
            processes = [root, *root.children(recursive=True)]
        except psutil.NoSuchProcess:
            pass
    if processes:
        if IS_WINDOWS:
            hwnds = list(windows) or find_windows({item.pid for item in processes})
            if hwnds:
                for hwnd in hwnds:
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                _, processes = psutil.wait_procs(processes, timeout=2.5)
        for item in processes:
            try:
                item.terminate()
            except psutil.Error:
                pass
        _, processes = psutil.wait_procs(processes, timeout=3)
        for item in processes:
            try:
                item.kill()
            except psutil.Error:
                pass
    else:
        process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def find_windows(pids: set[int]) -> list[int]:
    """Visible top-level windows belonging to any of ``pids`` (Windows only)."""
    if not IS_WINDOWS:
        return []
    found: list[int] = []

    def callback(hwnd, _lparam) -> bool:
        if hwnd and user32.IsWindowVisible(hwnd):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value in pids:
                found.append(int(hwnd))
        return True

    user32.EnumWindows(_EnumProc(callback), 0)
    return found


def hide_windows(hwnds: list[int]) -> None:
    """Minimize first (so exclusive-fullscreen games release the display), then hide."""
    if not IS_WINDOWS or not hwnds:
        return
    for hwnd in hwnds:
        user32.ShowWindowAsync(hwnd, SW_MINIMIZE)
    time.sleep(0.25)
    for hwnd in hwnds:
        user32.ShowWindowAsync(hwnd, SW_HIDE)
    time.sleep(0.1)


def show_windows(hwnds: list[int]) -> None:
    if not IS_WINDOWS or not hwnds:
        return
    alive = [hwnd for hwnd in hwnds if user32.IsWindow(hwnd)]
    for hwnd in alive:
        user32.ShowWindowAsync(hwnd, SW_SHOW)
    time.sleep(0.1)
    for hwnd in alive:
        user32.ShowWindowAsync(hwnd, SW_RESTORE)
    time.sleep(0.1)
    if alive:
        bring_to_front(alive[0])


def bring_to_front(hwnd: int) -> None:
    """Force a window to the foreground.

    Windows normally refuses foreground changes from a process that did not just
    receive keyboard/mouse input (controller input does not count), so a quick
    Alt tap is used to make the request count.
    """
    if not IS_WINDOWS or not hwnd:
        return
    user32.keybd_event(0x12, 0, 0, 0)  # Alt down
    user32.keybd_event(0x12, 0, 2, 0)  # Alt up
    user32.SetForegroundWindow(hwnd)


# -- full screen for a freshly started game -------------------------------------------------

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_EX_TOOLWINDOW = 0x00000080
GW_OWNER = 4
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
MONITOR_DEFAULTTONEAREST = 2

if IS_WINDOWS:

    class _RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", _RECT),
            ("rcWork", _RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    user32.SetWindowLongW.restype = wintypes.LONG
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]


def fullscreen_window(hwnd: int) -> bool:
    """Make a normal resizable window borderless and cover its whole screen.

    Only windows with a title bar and a sizing frame are touched, so exclusive-full-screen
    games, splash screens, dialogs and fixed-size windows are left alone.
    Returns True when the window was changed.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    if user32.GetWindow(hwnd, GW_OWNER):  # a dialog owned by another window
        return False
    if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return False
    style = user32.GetWindowLongW(hwnd, GWL_STYLE) & 0xFFFFFFFF
    if (style & WS_CAPTION) != WS_CAPTION or not style & WS_THICKFRAME:
        return False
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    area = info.rcMonitor
    if user32.IsZoomed(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    new_style = style & ~(WS_CAPTION | WS_THICKFRAME) & 0xFFFFFFFF
    user32.SetWindowLongW(hwnd, GWL_STYLE, ctypes.c_long(new_style - (1 << 32) if new_style >= 1 << 31 else new_style).value)
    user32.SetWindowPos(
        hwnd, 0, area.left, area.top, area.right - area.left, area.bottom - area.top,
        SWP_FRAMECHANGED | SWP_SHOWWINDOW,
    )
    return True


VK_F11 = 0x7A

if IS_WINDOWS:
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    user32.GetForegroundWindow.restype = wintypes.HWND


def _monitor_area(hwnd: int):
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    return info.rcMonitor


def covers_monitor(hwnd: int) -> bool:
    """True when the window already fills its whole screen."""
    if not IS_WINDOWS:
        return False
    area = _monitor_area(hwnd)
    rect = _RECT()
    if area is None or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    return (
        rect.left <= area.left + 2
        and rect.top <= area.top + 2
        and rect.right >= area.right - 2
        and rect.bottom >= area.bottom - 2
    )


def _eligible(hwnd: int) -> bool:
    """A real main window: visible, not a dialog or tool window, and not tiny (splash)."""
    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    if user32.GetWindow(hwnd, GW_OWNER):
        return False
    if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return False
    rect = _RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    return rect.right - rect.left >= 320 and rect.bottom - rect.top >= 200


def _foreground_in(pids: set[int]) -> bool:
    owner = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(owner))
    return owner.value in pids


def press_f11() -> None:
    user32.keybd_event(VK_F11, 0x57, 0, 0)
    user32.keybd_event(VK_F11, 0x57, 2, 0)  # key up


def fit_windows(pids: set[int], attempts: dict, done: set[int]) -> list[int]:
    """Put each new game window into full screen, like pressing F11 for you.

    For every new window: wait a second for the game to finish starting, bring it to the
    front, press F11, and a moment later check it. If it still doesn't fill the screen, fall
    back to making it borderless and stretching it. Windows that already fill the screen are
    left alone (F11 would take them OUT of full screen). ``attempts``/``done`` carry state
    between calls. Returns the windows F11 was sent to.
    """
    if not IS_WINDOWS:
        return []
    changed: list[int] = []
    now = time.monotonic()
    for hwnd in find_windows(pids):
        if hwnd in done or not _eligible(hwnd):
            continue
        if covers_monitor(hwnd):
            done.add(hwnd)
            continue
        state = attempts.setdefault(hwnd, {"seen": 0, "stage": "wait", "at": now})
        state["seen"] += 1
        if state["stage"] == "wait":
            if state["seen"] >= 3:
                bring_to_front(hwnd)
                state["stage"], state["at"] = "focus", now
        elif state["stage"] == "focus":
            if _foreground_in(pids):
                press_f11()
                changed.append(hwnd)
                state["stage"], state["at"] = "sent", now
            elif now - state["at"] > 3:  # never got focus: skip F11, use the fallback
                state["stage"], state["at"] = "sent", now - 2
            else:
                bring_to_front(hwnd)
        elif now - state["at"] >= 1.5:
            if not covers_monitor(hwnd):
                fullscreen_window(hwnd)
            done.add(hwnd)
    return changed
