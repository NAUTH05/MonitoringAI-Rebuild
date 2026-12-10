from pydantic import Field

from ..core.geometry import distance
from ..core.types import Rule, RuleParams, Signal


class Params(RuleParams):
    duration: float = Field(default=60, ge=1, le=86400, title="Đứng yên tối thiểu (giây)")
    tolerance: float = Field(default=0.025, ge=0.002, le=0.2, title="Sai số vị trí (tỷ lệ ảnh)")


class Parking(Rule):
    name = "illegal_parking"
    title = "Dừng đỗ sai vùng"
    description = "Theo dõi vị trí xe và thời gian đứng yên trong vùng cấu hình."
    Params = Params
    labels = {"car", "motorcycle", "truck", "bus"}

    def evaluate(self, track, zone, params, now, state):
        anchor = state.setdefault("anchor", track.foot)
        if distance(anchor, track.foot) > params.tolerance:
            state.update(anchor=track.foot, since=now, fired=False)
        if now - state["since"] >= params.duration:
            return Signal(
                self.name,
                "parking",
                track.id,
                zone["id"],
                state["since"],
                {"stationary_seconds": round(now - state["since"], 1)},
            )
