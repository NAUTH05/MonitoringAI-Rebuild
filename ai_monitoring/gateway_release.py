"""Pinned official release assets, verified before installation and every launch."""

import hashlib
import io
import os
import platform
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

VERSION = "1.10.0"
WINDOWS_ZIP = "59a5db8a77f6c364ec0ff604d42d3bc39455d7bdde344569753d62750bd20a8b"
WINDOWS_EXE = "2bd3bbeceb099eb24474e00efdb3f50477eb252295cd30c2ea2ee99709e7af96"
LINUX = "4446615151954aa0dd107f69f93cbc643058d891c685c02ac93c385c67c5b922"
BINARY = Path(__file__).resolve().parents[1] / "bin" / ("go2rtc.exe" if os.name == "nt" else "go2rtc")


def verified(data):
    return hashlib.sha256(data).hexdigest() == (WINDOWS_EXE if os.name == "nt" else LINUX)


def install():
    if platform.machine().lower() not in {"amd64", "x86_64"} or sys.platform not in {"win32", "linux"}:
        raise SystemExit("Supported releases: Windows/Linux x86_64")
    if BINARY.is_file() and verified(BINARY.read_bytes()):
        print(f"Verified go2rtc {VERSION} at {BINARY}")
        return
    asset = "go2rtc_win64.zip" if os.name == "nt" else "go2rtc_linux_amd64"
    url = f"https://github.com/AlexxIT/go2rtc/releases/download/v{VERSION}/{asset}"
    with urllib.request.urlopen(url, timeout=45) as response:
        data = response.read(64 * 1024**2)
    if os.name == "nt":
        if hashlib.sha256(data).hexdigest() != WINDOWS_ZIP:
            raise SystemExit("go2rtc archive SHA-256 mismatch")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            data = archive.read("go2rtc_windows_amd64.exe")
    if not verified(data):
        raise SystemExit("go2rtc executable SHA-256 mismatch")
    BINARY.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=BINARY.parent, delete=False) as temp:
        temp.write(data)
    path = Path(temp.name)
    try:
        path.chmod(0o755)
        path.replace(BINARY)
    finally:
        path.unlink(missing_ok=True)
    print(f"Installed verified go2rtc {VERSION} at {BINARY}")


if __name__ == "__main__":
    install()
