import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("CAMAI_DATA_DIR", "var")).resolve())
    database_url: str | None = field(default_factory=lambda: os.getenv("CAMAI_DATABASE_URL"))
    detector_model: str = field(default_factory=lambda: os.getenv("CAMAI_DETECTOR_MODEL", ""))
    detector_config: str = field(default_factory=lambda: os.getenv("CAMAI_DETECTOR_CONFIG", "models/detector.json"))
    plate_model: str = field(default_factory=lambda: os.getenv("CAMAI_PLATE_MODEL", ""))
    ocr_model: str = field(default_factory=lambda: os.getenv("CAMAI_OCR_MODEL", ""))
    ocr_config: str = field(default_factory=lambda: os.getenv("CAMAI_OCR_CONFIG", ""))
    provider: str = field(default_factory=lambda: os.getenv("CAMAI_PROVIDER", "CPUExecutionProvider"))
    secure_cookie: bool = field(default_factory=lambda: os.getenv("CAMAI_SECURE_COOKIE", "false").lower() == "true")
    start_worker: bool = True
    gateway_enabled: bool = field(
        default_factory=lambda: os.getenv("CAMAI_MEDIA_GATEWAY_ENABLED", "false").lower() == "true"
    )
    gateway_api: str = field(default_factory=lambda: os.getenv("CAMAI_MEDIA_GATEWAY_API_URL", "http://127.0.0.1:1984"))
    gateway_rtsp: str = field(
        default_factory=lambda: os.getenv("CAMAI_MEDIA_GATEWAY_RTSP_URL", "rtsp://127.0.0.1:8554")
    )
    gateway_webrtc: str = field(default_factory=lambda: os.getenv("CAMAI_MEDIA_GATEWAY_WEBRTC_PORT", "8555"))
    session_hours: int = 12
    capture_limit: int = 2
    stale_seconds: float = 10

    def __post_init__(self):
        self.data_dir = Path(self.data_dir).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "evidence").mkdir(exist_ok=True)
        # A legacy explicit single model takes precedence over the installed model bundle.
        if self.detector_model:
            self.detector_config = ""
        elif self.detector_config == "models/detector.json" and not Path(self.detector_config).is_file():
            self.detector_config = ""
        if self.database_url is None:
            self.database_url = "sqlite:///" + str(self.data_dir / "monitoring.db").replace("\\", "/")
