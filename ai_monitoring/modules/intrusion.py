from typing import Literal

from pydantic import Field

from ..core.types import Rule, RuleParams, Signal

OBJECTS = {"person", "bicycle", "motorcycle", "car", "bus", "truck"}


class Params(RuleParams):
    duration: float = Field(default=1, ge=0, le=3600, title="Hiện diện tối thiểu (giây)")
    target: Literal["person", "all"] = Field(default="person", title="Đối tượng xâm nhập")


class Intrusion(Rule):
    name = "intrusion"
    title = "Xâm nhập vùng cấm"
    description = "Cảnh báo người và/hoặc phương tiện trong vùng đủ thời gian, không loại trừ người ngồi xe."
    Params = Params
    labels = OBJECTS

    def required_labels(self, params):
        return OBJECTS if params.get("target") == "all" else {"person"}

    def supports_labels(self, labels, params):
        required = self.required_labels(params) - {"bicycle"}
        return required <= labels

    def accepts(self, track, params):
        return params.target == "all" or track.label == "person"

    def evaluate(self, track, zone, params, now, state):
        if now - state["since"] >= params.duration:
            return Signal(
                self.name,
                "intrusion",
                track.id,
                zone["id"],
                state["since"],
                {
                    "duration": round(now - state["since"], 3),
                    "target": params.target,
                    "object_label": track.label,
                    "roi_point": list(track.foot),
                    **track.attributes,
                },
            )
