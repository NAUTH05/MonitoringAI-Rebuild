import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .security import validate_source


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(StrictModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=10, max_length=128)


class Login(StrictModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


class CameraInput(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,62}$")
    name: str = Field(min_length=1, max_length=120)
    area: str = Field(default="", max_length=120)
    source_kind: Literal["rtsp", "demo", "file"] = "rtsp"
    video_id: str = Field(default="", max_length=36)
    file_loop: bool = False
    main_url: str = Field(default="", max_length=4000)
    sub_url: str = Field(default="", max_length=4000)
    enabled: bool = True
    fps: float = Field(default=0, ge=0, allow_inf_nan=False)
    priority: int = Field(default=1, ge=1, le=5)
    expected_version: int | None = None

    @field_validator("main_url", "sub_url")
    @classmethod
    def sources(cls, value):
        return validate_source(value.strip())


class Zone(StrictModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["polygon", "lane", "line"] = "polygon"
    points: list[tuple[float, float]] = Field(min_length=2, max_length=64)
    direction: list[tuple[float, float]] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def geometry(self):
        from .core.geometry import valid_polygon

        for point in self.points + self.direction:
            if any(not math.isfinite(v) or v < 0 or v > 1 for v in point):
                raise ValueError("Tọa độ phải nằm trong [0, 1]")
        if self.kind == "line":
            if len(self.points) != 2 or self.points[0] == self.points[1]:
                raise ValueError("Vạch cần hai điểm khác nhau")
        elif not valid_polygon(self.points):
            raise ValueError("Vùng cần ít nhất ba đỉnh, có diện tích và không tự cắt")
        if self.kind == "lane" and (len(self.direction) != 2 or self.direction[0] == self.direction[1]):
            raise ValueError("Làn cần mũi tên hai điểm khác nhau")
        return self


class ZoneUpdate(StrictModel):
    expected_version: int = Field(ge=1)
    zones: list[Zone] = Field(max_length=50)

    @field_validator("zones")
    @classmethod
    def unique_ids(cls, zones):
        if len({z.id for z in zones}) != len(zones):
            raise ValueError("Mã vùng không được trùng")
        return zones


class CameraToggle(StrictModel):
    enabled: bool
    expected_version: int = Field(ge=1)


class VideoImport(StrictModel):
    path: str = Field(min_length=1, max_length=2048)


class PlaybackInput(StrictModel):
    action: Literal["pause", "resume", "restart", "seek"]
    position: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def seek_position(self):
        if (self.action == "seek") != (self.position is not None):
            raise ValueError("Chỉ thao tác tua cần mốc thời gian")
        return self


class TelegramInput(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    token: str = Field(default="", max_length=200, pattern=r"^(?:[0-9]{5,16}:[A-Za-z0-9_-]{20,180})?$")
    enabled: bool = False
    chat_ids: list[str] = Field(default_factory=list, max_length=20)
    scope: Literal["all", "selected"] = "selected"
    camera_ids: list[str] = Field(default_factory=list, max_length=1000)
    modules: list[Literal["intrusion", "illegal_parking", "wrong_way", "lpr"]] = Field(default_factory=list)
    min_severity: Literal["low", "medium", "high", "critical"] = "high"
    cooldown: int = Field(default=30, ge=5, le=86400)

    @field_validator("chat_ids")
    @classmethod
    def recipients(cls, values):
        if any(not re.fullmatch(r"-?[0-9]{1,20}", value) for value in values):
            raise ValueError("Chat ID phải là số (nhóm có thể bắt đầu bằng dấu -)")
        return list(dict.fromkeys(values))


class Schedule(StrictModel):
    days: list[int] = Field(min_length=1, max_length=7)
    start: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @field_validator("days")
    @classmethod
    def valid_days(cls, days):
        if any(d < 1 or d > 7 for d in days) or len(set(days)) != len(days):
            raise ValueError("Ngày từ 1 (thứ hai) đến 7 (chủ nhật), không trùng")
        return days


class ModuleInput(StrictModel):
    enabled: bool = False
    test_mode: bool = False
    zone_ids: list[str] = Field(default_factory=list, max_length=50)
    schedule: list[Schedule] = Field(default_factory=list, max_length=20)
    params: dict = Field(default_factory=dict)
    expected_version: int = Field(ge=0)


class ReviewInput(StrictModel):
    review: Literal["new", "reviewing", "confirmed", "false_positive", "insufficient"] | None = None
    plate: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("plate")
    @classmethod
    def normalize_plate(cls, value):
        return re.sub(r"[^A-Z0-9]", "", value.upper()) if value is not None else None


class UserInput(Credentials):
    role: Literal["admin", "operator", "viewer"] = "viewer"
    scope: Literal["all", "selected"] = "selected"
    camera_ids: list[str] = Field(default_factory=list, max_length=1000)


class LayoutInput(StrictModel):
    order: list[str] = Field(default_factory=list, max_length=1000)
    page_size: Literal[1, 4, 9, 16] = 4


class ExportInput(StrictModel):
    camera_id: str | None = None
    module: str | None = None
    review: str | None = None
    plate: str | None = None
    is_test: bool = False
    start: float | None = None
    end: float | None = None
