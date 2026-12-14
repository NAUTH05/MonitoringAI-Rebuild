"""Own one pinned go2rtc child. Only this module sees camera URLs and private stream names."""

import base64
import hashlib
import http.client
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import threading
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit

from sqlalchemy import select

from .db import Camera
from .gateway_release import BINARY, VERSION, verified
from .security import validate_source

CONFIG = Path(__file__).resolve().parents[1] / "config/go2rtc.yaml"
LOCAL = "127.0.0.1"
log = logging.getLogger(__name__)


class GatewayError(Exception):
    """Safe, predefined messages for the dashboard."""


def ports(settings):
    result = []
    for url, scheme in [(settings.gateway_api, "http"), (settings.gateway_rtsp, "rtsp")]:
        if not re.fullmatch(scheme + r"://127\.0\.0\.1:[0-9]{1,5}", url):
            raise ValueError
        result.append(urlsplit(url).port)
    result.append(int(settings.gateway_webrtc))
    if len(set(result)) != 3 or any(not 1 <= n <= 65535 for n in result):
        raise ValueError
    return tuple(result)


def stream_name(camera):
    # The immutable ID and randomized vault ciphertext persist across app restarts.
    # Changing the source rotates the private path, never reusing an old producer.
    key = camera.id + ":" + (camera.sub_secret or camera.main_secret)
    return "cam_" + hashlib.sha256(key.encode()).hexdigest()[:40]


class Gateway:
    def __init__(self, settings, db, vault):
        self.settings, self.db, self.vault = settings, db, vault
        self.child = None
        self.ready = False
        self.error = ""
        self.restarts = 0
        self.last_failure = ""
        self.names = {}
        self.issues = {}
        self.formats = {}
        self.generations = {}
        self.stop = threading.Event()
        self.changed = threading.Event()
        self.thread = threading.Thread(target=self._watch, name="go2rtc-supervisor", daemon=True)
        self.ports = ()
        self.authorization = ""

    def info(self):
        return dict(
            enabled=self.settings.gateway_enabled,
            ready=self.ready,
            version=VERSION,
            error=self.error,
            last_failure=self.last_failure,
            restarts=self.restarts,
            ports=self.ports,
        )

    def name(self, camera):
        if self.ready and camera.enabled and camera.source_kind == "rtsp":
            name = self.names.get(camera.id)
            if name and name == stream_name(camera):
                return name
        return None

    def pending(self, camera):
        return (
            self.ready
            and camera.enabled
            and camera.source_kind == "rtsp"
            and not self.name(camera)
            and camera.id not in self.issues
        )

    def restream(self, camera):
        name = self.name(camera)
        if name:
            return f"rtsp://{LOCAL}:{self.ports[1]}/{name}?generation={self.generations.get(camera.id, 0)}"
        return None

    def _request(self, method, path, **params):
        # http.client never follows redirects, uses system proxies or logs query strings.
        conn = http.client.HTTPConnection(LOCAL, self.ports[0], timeout=3 if "video" in params else 1)
        try:
            if self.child is None or self.child.poll() is not None:
                raise OSError
            if params:
                path += "?" + urlencode(params)
            conn.request(method, path, headers={"Authorization": self.authorization})
            res = conn.getresponse()
            data = res.read(1024 * 1024)
            if res.status != 200:
                raise OSError
            return data
        finally:
            conn.close()

    def _launch(self):
        if not BINARY.is_file() or not verified(BINARY.read_bytes()):
            raise GatewayError("Thiếu go2rtc hoặc sai SHA-256. Chạy python -m ai_monitoring.gateway_release")
        for port in self.ports:
            try:
                with socket.socket(type=socket.SOCK_DGRAM if port == self.ports[2] else socket.SOCK_STREAM) as sock:
                    sock.bind((LOCAL, port))
            except OSError:
                raise GatewayError(f"Cổng go2rtc {port} đang bận. Kiểm tra cấu hình cổng.") from None
        api, rtsp, rtc = self.ports
        key = secrets.token_hex(32)
        self.authorization = "Basic " + base64.b64encode(("monitoring:" + key).encode()).decode()
        # A private working copy lets DELETE patch the empty streams map without editing the template.
        directory = self.settings.data_dir / "gateway"
        directory.mkdir(mode=0o700, exist_ok=True)
        config = directory / f"go2rtc-{api}.yaml"
        config.write_bytes(CONFIG.read_bytes())
        env = {
            k: os.environ[k] for k in ("SystemRoot", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH") if k in os.environ
        }
        env.update(CAMAI_GATEWAY_KEY=key, CAMAI_API_PORT=str(api), CAMAI_RTSP_PORT=str(rtsp), CAMAI_RTC_PORT=str(rtc))
        self.child = subprocess.Popen(
            [str(BINARY), "-config", str(config)],
            cwd=directory,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for _ in range(30):
            if self.stop.wait(0.1) or self.child.poll() is not None:
                break
            try:
                if json.loads(self._request("GET", "/api"))["version"] == VERSION:
                    with socket.create_connection((LOCAL, rtsp), timeout=0.5):
                        return
            except (OSError, http.client.HTTPException, ValueError, KeyError):
                pass
        raise GatewayError("go2rtc không qua kiểm tra phiên bản, API hoặc RTSP khi khởi động")

    def _format_changes(self):
        # go2rtc may reconnect in place and keep old H.264/HEVC parameter sets on consumers.
        # Compare only video parameters, never session IDs, credentials or RTP counters.
        try:
            streams = json.loads(self._request("GET", "/api/streams"))
        except (OSError, http.client.HTTPException, ValueError):
            # A delayed or truncated statistics response need not disconnect every viewer.
            # The supervisor checks the process and /api separately on each cycle.
            return set()
        changed = set()
        for cid, name in self.names.items():
            producers = streams.get(name, {}).get("producers") or []
            if not producers:
                continue
            producer = producers[0]
            if producer.get("bytes_recv"):
                self.issues.pop(cid, None)
            video = producer.get("sdp", "").partition("m=video ")[2].split("\nm=", 1)[0]
            codec = tuple(line for line in video.splitlines() if line.startswith(("a=fmtp:", "a=rtpmap:")))
            if codec and self.formats.setdefault(cid, codec) != codec:
                changed.add(cid)
        return changed

    def _sync(self, refresh=()):
        with self.db.session() as db:
            cameras = db.scalars(select(Camera).where(Camera.enabled.is_(True), Camera.source_kind == "rtsp")).all()
        desired = {c.id: stream_name(c) for c in cameras}
        for cid, name in list(self.names.items()):
            if desired.get(cid) != name or cid in refresh:
                if self.stop.is_set():
                    return
                try:
                    self._request("DELETE", "/api/streams", src=name)
                except OSError:
                    # v1.10 may report a YAML patch failure after removing an ephemeral stream.
                    # Confirm removal before deciding whether the child needs recovery.
                    if name in json.loads(self._request("GET", "/api/streams")):
                        raise
                self.names.pop(cid, None)
                self.formats.pop(cid, None)
                if cid in refresh:
                    self.generations[cid] = self.generations.get(cid, 0) + 1
                else:
                    self.generations.pop(cid, None)
        self.issues = {cid: error for cid, error in self.issues.items() if cid in desired}
        probes = []
        for camera in cameras:
            if self.stop.is_set():
                break
            cid, name = camera.id, desired[camera.id]
            if self.names.get(cid) == name:
                continue
            try:
                src = validate_source(self.vault.decrypt(camera.sub_secret or camera.main_secret))
                if not src or re.fullmatch(r"cam_[0-9a-f]{40}", unquote(urlsplit(src).path).lstrip("/")):
                    raise ValueError
                # PATCH is ephemeral in the pinned release. PUT would write the URL to YAML.
                self._request("PATCH", "/api/streams", name=name, src=src + "#backchannel=0")
                self.names[cid] = name
                self.issues.pop(cid, None)
            except (ValueError, OSError, http.client.HTTPException):
                self.issues[cid] = "Không đăng ký được luồng go2rtc. Kiểm tra địa chỉ RTSP."
                continue
            probes.append((cid, name))
        for cid, name in probes:
            if self.stop.is_set() or self.changed.is_set():
                break
            try:
                self._request("GET", "/api/streams", src=name, video="")
            except (OSError, http.client.HTTPException):
                self.issues[cid] = "Chưa nhận được video. Kiểm tra RTSP, tài khoản và kết nối camera."

    def _terminate(self):
        self.ready = False
        self.names.clear()
        self.formats.clear()
        self.generations.clear()
        if self.child and self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait(timeout=2)
        self.child = None

    def _ensure(self, starting=False):
        try:
            if self.child is None:
                self._launch()
                self.ready = True
                self.error = ""
                self.changed.set()
            elif self.child.poll() is not None:
                raise GatewayError("go2rtc đã dừng bất ngờ")
            else:
                self._request("GET", "/api")
            if not starting:
                refresh = self._format_changes() if self.names else set()
                if self.changed.is_set() or refresh:
                    self.changed.clear()
                    self._sync(refresh)
            return True
        except Exception as error:
            self.error = str(error) if isinstance(error, GatewayError) else "Không liên lạc được với go2rtc"
            self.last_failure = self.error
            log.warning("%s. Dùng đường video dự phòng.", self.error.rstrip("."))
            if self.child:
                self.restarts += 1
            self._terminate()
            return False

    def start(self):
        if not self.settings.gateway_enabled or self.thread.is_alive():
            return
        try:
            self.ports = ports(self.settings)
        except ValueError:
            self.error = "Cấu hình go2rtc cần 127.0.0.1 và ba cổng hợp lệ khác nhau"
            return
        # Probe the child synchronously, then restore camera streams in the background.
        self._ensure(starting=True)
        self.thread.start()

    def _watch(self):
        delay = 1
        while not self.stop.is_set():
            if self.ready:
                self.changed.wait(2)
            else:
                self.stop.wait(delay)
            if self.stop.is_set():
                break
            if self._ensure():
                delay = 1
            else:
                delay = min(delay * 2, 30)

    def close(self):
        self.stop.set()
        self.changed.set()
        if self.thread.is_alive():
            self.thread.join(timeout=6)
        self._terminate()
