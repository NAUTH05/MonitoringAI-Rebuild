from datetime import datetime, timedelta, timezone

from ..modules import REGISTRY
from .geometry import inside


def in_schedule(windows, timestamp):
    if not windows:
        return True
    dt = datetime.fromtimestamp(timestamp, timezone(timedelta(hours=7)))
    minute = dt.hour * 60 + dt.minute
    today, yesterday = dt.isoweekday(), (dt.isoweekday() - 2) % 7 + 1
    for window in windows:
        start = sum(int(n) * mul for n, mul in zip(window["start"].split(":"), (60, 1)))
        end = sum(int(n) * mul for n, mul in zip(window["end"].split(":"), (60, 1)))
        if start == end and today in window["days"]:
            return True
        if start < end and today in window["days"] and start <= minute < end:
            return True
        if start > end and (
            (today in window["days"] and minute >= start) or (yesterday in window["days"] and minute < end)
        ):
            return True
    return False


class RuleEngine:
    def __init__(self, max_gap=2.5):
        self.states = {}
        self.max_gap = max_gap

    def clear_camera(self, camera_id):
        self.states = {k: v for k, v in self.states.items() if k[0] != camera_id}

    def process(self, camera_id, config, zones, tracks, timestamp):
        rule = REGISTRY[config.module]
        prefix = (camera_id, config.module)
        active = set()
        visible = {track.id for track in tracks}
        signals = []
        if config.enabled and in_schedule(config.schedule, timestamp):
            params = rule.Params(**config.params)
            for track in tracks:
                if (
                    track.label not in rule.labels
                    or track.confidence < params.confidence
                    or not rule.accepts(track, params)
                ):
                    continue
                for zone in zones:
                    if (
                        zone["id"] not in config.zone_ids
                        or zone["kind"] not in rule.kinds
                        or not inside(rule.point(track, params), zone["points"])
                    ):
                        continue
                    key = (*prefix, track.id, zone["id"])
                    active.add(key)
                    state = self.states.get(key)
                    if (
                        state is None
                        or timestamp - state["last"] > self.max_gap
                        or state["version"] != config.version
                        or (state.pop("missing", False) and timestamp - state["last"] >= 0.4)
                    ):
                        state = {"since": timestamp, "last": timestamp, "fired": False, "version": config.version}
                        self.states[key] = state
                    state["last"] = timestamp
                    signal = rule.evaluate(track, zone, params, timestamp, state)
                    if signal and not state["fired"]:
                        state["fired"] = True
                        signals.append(signal)
        for key in list(self.states):
            if key[:2] == prefix and key not in active:
                state = self.states[key]
                # Bridge a momentary lost detection only for an already confirmed intrusion.
                # A visible exit or an incomplete dwell must always reset immediately.
                if (
                    config.module == "intrusion"
                    and config.enabled
                    and in_schedule(config.schedule, timestamp)
                    and state["version"] == config.version
                    and state["fired"]
                    and key[2] not in visible
                    and timestamp - state["last"] < 0.4
                ):
                    state["missing"] = True
                    continue
                del self.states[key]
        return signals
