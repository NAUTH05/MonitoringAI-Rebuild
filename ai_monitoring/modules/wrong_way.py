from pydantic import Field

from ..core.geometry import distance
from ..core.types import Rule, RuleParams, Signal


class Params(RuleParams):
    displacement: float = Field(default=0.08, ge=0.01, le=0.8, title="Quãng di chuyển tối thiểu (tỷ lệ ảnh)")
    duration: float = Field(default=0.5, ge=0.2, le=30, title="Thời gian theo dõi tối thiểu (giây)")
    cosine: float = Field(default=-0.6, ge=-1, le=-0.1, title="Ngưỡng hướng ngược (cosine)")


class WrongWay(Rule):
    name = "wrong_way"
    title = "Đi ngược chiều"
    description = "Đối chiếu quỹ đạo xe với mũi tên hướng được phép của làn."
    kinds = {"lane"}
    Params = Params
    labels = {"car", "motorcycle", "truck", "bus"}

    def evaluate(self, track, zone, params, now, state):
        anchor = state.setdefault("anchor", track.foot)
        if now - state["since"] < params.duration or distance(anchor, track.foot) < params.displacement:
            return
        a, b = zone["direction"]
        dx, dy = track.foot[0] - anchor[0], track.foot[1] - anchor[1]
        ux, uy = b[0] - a[0], b[1] - a[1]
        cos = (dx * ux + dy * uy) / max(1e-9, distance(anchor, track.foot) * distance(a, b))
        if cos <= params.cosine:
            return Signal(
                self.name,
                "wrong_way",
                track.id,
                zone["id"],
                state["since"],
                {"cosine": round(cos, 3), "trajectory": [anchor, track.foot]},
            )
