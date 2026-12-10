from typing import Literal

from pydantic import Field

from ..core.types import Rule, RuleParams, Signal


class Params(RuleParams):
    target: Literal["all", "person", "vehicle", "rider_candidate"] = Field(default="all", title="Đối tượng ghi nhận")
    duration: float = Field(default=0, ge=0, le=3600, title="Hiện diện tối thiểu (giây)")


class Objects(Rule):
    name = "object_detection"
    title = "Phát hiện người và xe"
    description = "Ghi nhận đối tượng trong vùng, không cần OCR. Người trên xe là quan hệ hình học cần xác minh."
    Params = Params
    labels = {"person", "bicycle", "motorcycle", "car", "bus", "truck"}

    def required_labels(self, params):
        target = params.get("target", "all")
        if target == "person":
            return {"person"}
        if target == "vehicle":
            return self.labels - {"person"}
        if target == "rider_candidate":
            return {"person", "motorcycle", "bicycle"}
        return self.labels

    def evaluate(self, track, zone, params, now, state):
        if params.target == "person" and track.label != "person":
            return
        if params.target == "vehicle" and track.label == "person":
            return
        if params.target == "rider_candidate" and track.attributes.get("relation") != "rider_candidate":
            state["since"] = now
            return
        if now - state["since"] >= params.duration:
            return Signal(
                self.name,
                "object_observed",
                track.id,
                zone["id"],
                state["since"],
                {
                    "label": track.label,
                    "confidence": round(track.confidence, 4),
                    "box": track.box,
                    "observation_only": True,
                    **track.attributes,
                },
            )
