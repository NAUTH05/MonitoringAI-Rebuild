import hashlib
import hmac
import secrets
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from cryptography.fernet import Fernet
from fastapi import HTTPException


def password_hash(password: str):
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
    return salt + ":" + digest


def verify_password(password: str, stored: str):
    try:
        salt, expected = stored.split(":", 1)
        actual = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Vault:
    def __init__(self, directory: Path):
        keyfile = directory / "secret.key"
        try:
            with keyfile.open("xb") as stream:
                stream.write(Fernet.generate_key())
            keyfile.chmod(0o600)
        except FileExistsError:
            pass
        self.fernet = Fernet(keyfile.read_bytes())

    def encrypt(self, text):
        return self.fernet.encrypt(text.encode()).decode() if text else ""

    def decrypt(self, text):
        return self.fernet.decrypt(text.encode()).decode() if text else ""


def validate_source(url: str):
    if not url:
        return url
    parsed = urlsplit(url)
    try:
        parsed.port
    except ValueError:
        raise ValueError("Cổng RTSP không hợp lệ") from None
    if parsed.scheme not in {"rtsp", "rtsps"} or not parsed.hostname:
        raise ValueError("Nguồn camera phải là địa chỉ RTSP hoặc RTSPS hợp lệ")
    if "#" in url or any(c.isspace() or ord(c) < 32 for c in url):
        raise ValueError("Địa chỉ camera không hợp lệ")
    return url


def redacted_url(url):
    if not url:
        return ""
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if ":" in host:
        host = "[" + host + "]"
    if parsed.port:
        host += ":" + str(parsed.port)
    return urlunsplit((parsed.scheme, host, "", "", ""))


def require_role(user, *roles):
    if user.role not in roles:
        raise HTTPException(403, "Bạn không có quyền thực hiện thao tác này")


def allowed(user, camera_id):
    return user.role == "admin" or user.scope == "all" or camera_id in user.camera_ids


def check_camera(user, camera_id):
    if not allowed(user, camera_id):
        raise HTTPException(403, "Camera ngoài phạm vi được cấp")
