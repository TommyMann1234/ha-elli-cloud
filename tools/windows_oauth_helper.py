"""Optional Windows helper to capture the PKCE OAuth callback URL without browser DevTools.

Registers a temporary per-user URL scheme handler ONLY under:
    HKEY_CURRENT_USER\\Software\\Classes\\com.elli.ios.emsp
No administrator privileges are required. It never automates login or CAPTCHAs;
it only receives the redirect URL after you sign in interactively in your browser.

Usage:
    python tools/windows_oauth_helper.py capture "<AUTHORIZATION_URL>"
    python tools/windows_oauth_helper.py cleanup
"""
from __future__ import annotations

import pathlib
import sys
import time
import webbrowser

if sys.platform != "win32":
    print("This optional helper script is only intended for Windows.")
    sys.exit(1)

import winreg  # noqa: E402

SCHEME = "com.elli.ios.emsp"
KEY_BASE = rf"Software\Classes\{SCHEME}"
MARKER = "URL:Elli OAuth Temporary Callback (ha-elli-cloud)"
OUT_FILE = pathlib.Path(__file__).with_name("elli_callback.txt")


def _python_exe() -> str:
    exe = pathlib.Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return str(pythonw if pythonw.exists() else exe)


def _existing_description() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY_BASE) as key:
            value, _ = winreg.QueryValueEx(key, "")
            return str(value)
    except FileNotFoundError:
        return None


def register(force: bool = False) -> None:
    existing = _existing_description()
    if existing and existing != MARKER and not force:
        print(
            f"Refusing to overwrite existing handler for {SCHEME}:// ({existing!r}).\n"
            "Pass --force if you intentionally want to replace it."
        )
        sys.exit(1)

    cmd = f'"{_python_exe()}" "{pathlib.Path(__file__).resolve()}" --receive "%1"'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY_BASE) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, MARKER)
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{KEY_BASE}\shell\open\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, cmd)


def cleanup(force: bool = False) -> None:
    existing = _existing_description()
    if existing and existing != MARKER and not force:
        print(f"Skipping registry removal: {SCHEME}:// belongs to another handler ({existing!r}).")
    else:
        for sub in (
            rf"{KEY_BASE}\shell\open\command",
            rf"{KEY_BASE}\shell\open",
            rf"{KEY_BASE}\shell",
            KEY_BASE,
        ):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
            except FileNotFoundError:
                pass
    if OUT_FILE.exists():
        OUT_FILE.unlink()


def receive(callback_url: str) -> None:
    OUT_FILE.write_text(callback_url.strip(), encoding="utf-8")


def capture(auth_url: str, timeout_seconds: int = 300, force: bool = False) -> None:
    if OUT_FILE.exists():
        OUT_FILE.unlink()
    register(force=force)
    try:
        print("Opening login URL in your default browser ...")
        print("Please sign in manually and click 'Open' when your browser asks to launch the handler.")
        webbrowser.open(auth_url)

        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if OUT_FILE.exists():
                callback_url = OUT_FILE.read_text(encoding="utf-8").strip()
                if callback_url:
                    print("\nCallback URL received! Paste this into Home Assistant:\n")
                    print(callback_url)
                    print()
                    return
            time.sleep(0.5)
        print("Timed out waiting for callback URL.")
        sys.exit(1)
    finally:
        cleanup(force=force)


def main() -> None:
    args = sys.argv[1:]
    force = "--force" in args
    args = [a for a in args if a != "--force"]

    if len(args) == 2 and args[0] == "capture":
        capture(args[1], force=force)
    elif len(args) == 2 and args[0] == "--receive":
        receive(args[1])
    elif len(args) == 1 and args[0] == "cleanup":
        cleanup(force=force)
        print("Temporary handler removed.")
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
