"""The program that reads the bank's SMS from Messages on this Mac (PRODUCT.md, R35).

It is an app of its own, so that macOS gives Full Disk Access to it alone, not to this backend or a terminal.
"""
import json
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

from config import DATA_DIR, MESSAGES_DB

AVAILABLE = sys.platform == "darwin"
SOURCE = Path(__file__).parent / "read_card_messages.swift"
PROGRAM = DATA_DIR / "Expense Card Messages.app"
BUILT_FROM = DATA_DIR / "Expense Card Messages.swift"


def _run(*command):
    subprocess.run([str(c) for c in command], check=True, capture_output=True, timeout=120)


def build():
    """Only when its source changed: macOS wants Full Disk Access turned on again after each build."""
    if PROGRAM.exists() and BUILT_FROM.exists() and BUILT_FROM.read_bytes() == SOURCE.read_bytes():
        return
    contents = PROGRAM / "Contents"
    (contents / "MacOS").mkdir(parents=True, exist_ok=True)
    _run("swiftc", "-O", SOURCE, "-o", contents / "MacOS/read-card-messages")
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": "local.expense.card-messages", "CFBundleName": PROGRAM.stem,
        "CFBundleExecutable": "read-card-messages", "CFBundlePackageType": "APPL", "LSUIElement": True}))
    _run("codesign", "--force", "--sign", "-", PROGRAM)
    BUILT_FROM.write_bytes(SOURCE.read_bytes())


def read() -> dict:
    """{state, messages, purchases}: what the program finds in Messages now."""
    build()
    with tempfile.TemporaryDirectory() as folder:  # only this user can look into it, and it is gone right after
        out = Path(folder) / "found.json"
        out.touch()
        # Started with `open`, the program is asked for its own rights. Started directly, macOS would ask for ours.
        _run("open", "-g", "-n", "-W", "--stdout", out, *(["--env", f"MESSAGES_DB={MESSAGES_DB}"] if MESSAGES_DB else []), PROGRAM)
        return json.loads(out.read_text())


def ask_for_access():
    """Show the switch, and the program in Finder in case it has to be dragged into the list."""
    for command in (["open", "-R", str(PROGRAM)],
                    ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"]):
        subprocess.run(command, check=False, timeout=30)
