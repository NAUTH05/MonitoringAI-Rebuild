import re

from pydantic import Field

from ..core.types import Rule, RuleParams, Signal


class Params(RuleParams):
    consensus: int = Field(default=3, ge=1, le=20, title="Số lần đọc đồng thuận")


class LicensePlate(Rule):
    name = "lpr"
    title = "Chụp xe và đọc biển số"
    description = "Ghi nhận biển qua nhiều ảnh; cần model biển số và OCR đã cấu hình."
    Params = Params
    labels = {"car", "motorcycle", "truck", "bus"}

    def evaluate(self, track, zone, params, now, state):
        plate = re.sub(r"[^A-Z0-9]", "", track.plate.upper())
        if not 5 <= len(plate) <= 12:
            return
        counts = state.setdefault("reads", {})
        counts[plate] = counts.get(plate, 0) + 1
        if counts[plate] >= params.consensus:
            return Signal(
                self.name, "plate_read", track.id, zone["id"], state["since"], {"observations": counts[plate]}, plate
            )
