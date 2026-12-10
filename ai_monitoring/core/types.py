from dataclasses import dataclass, field

from pydantic import Field

from ..schemas import StrictModel


@dataclass
class Track:
    id: str
    label: str
    box: tuple[float, float, float, float]
    confidence: float = 1.0
    plate: str = ""
    attributes: dict = field(default_factory=dict)

    @property
    def foot(self):
        return ((self.box[0] + self.box[2]) / 2, self.box[3])


@dataclass
class Signal:
    module: str
    event_type: str
    track_id: str
    zone_id: str
    start: float
    details: dict = field(default_factory=dict)
    plate: str = ""


class RuleParams(StrictModel):
    confidence: float = Field(default=0.45, ge=0.1, le=1, title="Độ tin cậy tối thiểu")
    severity: str = Field(default="medium", pattern="^(low|medium|high|critical)$", title="Mức độ")


class Rule:
    name: str
    title: str
    description: str
    kinds = {"polygon", "lane"}
    Params = RuleParams
    labels: set[str] = set()

    def __init__(self):
        self.states = {}

    def evaluate(self, track, zone, params, now, state):
        raise NotImplementedError

    def required_labels(self, params):
        return self.labels

    def supports_labels(self, labels, params):
        return bool(self.required_labels(params) & labels)

    def accepts(self, track, params):
        return True

    def point(self, track, params):
        return track.foot

    def describe(self):
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "zone_kinds": sorted(self.kinds),
            "schema": self.Params.model_json_schema(),
        }
