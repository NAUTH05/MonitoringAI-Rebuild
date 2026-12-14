from datetime import datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from ai_monitoring.core.rules import RuleEngine, in_schedule
from ai_monitoring.core.types import Track
from ai_monitoring.modules import REGISTRY
from ai_monitoring.schemas import Zone

ZONE = {"id": "z", "kind": "polygon", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}


def cfg(module="intrusion", **params):
    return SimpleNamespace(
        module=module,
        enabled=True,
        schedule=[],
        zone_ids=["z"],
        version=1,
        params=REGISTRY[module].Params(**params).model_dump(),
    )


def person(x=0.4, id="p"):
    return Track(id, "person", (x, 0.2, x + 0.1, 0.6))


def car(x=0.4, plate=""):
    return Track("car", "car", (x, 0.2, x + 0.1, 0.6), plate=plate)


def test_intrusion_dwell_dedup_and_reentry():
    engine, config = RuleEngine(), cfg(duration=2)
    assert engine.process("cam", config, [ZONE], [person()], 0) == []
    assert len(engine.process("cam", config, [ZONE], [person()], 2)) == 1
    assert engine.process("cam", config, [ZONE], [person()], 3) == []
    engine.process("cam", config, [ZONE], [], 4)
    engine.process("cam", config, [ZONE], [person()], 5)
    assert len(engine.process("cam", config, [ZONE], [person()], 7)) == 1


def test_unobserved_gap_does_not_count_as_dwell():
    engine, config = RuleEngine(), cfg(duration=5)
    engine.process("cam", config, [ZONE], [person()], 0)
    assert engine.process("cam", config, [ZONE], [person()], 20) == []


def test_occlusion_only_protects_confirmed_tracks_and_visible_exit_resets():
    engine, config = RuleEngine(), cfg(duration=1)

    def step(at, *people):
        return engine.process("cam", config, [ZONE], people, at)

    pair = [person(), person(0.65, "second")]
    assert not step(0, *pair)
    assert len(step(1, *pair)) == 2
    assert not step(1.1)
    assert not step(1.25, *pair)
    assert not step(1.3, person(1.1))
    assert not step(1.4, *pair)
    assert len(step(2.41, *pair)) == 1
    assert not step(2.5)
    assert not step(3, *pair)
    assert len(step(4.1, *pair)) == 2


def test_fast_crossing_and_missed_detection_do_not_invent_dwell():
    engine, config = RuleEngine(), cfg(duration=1)
    for at, tracks in [
        (0, [person(0.1)]),
        (0.2, [person(0.8)]),
        (0.3, [person(1.2)]),
        (0.4, [person()]),
        (0.5, []),
        (1.45, [person()]),
    ]:
        assert not engine.process("cam", config, [ZONE], tracks, at)


@pytest.mark.parametrize("label", ["person", "bicycle", "motorcycle", "car", "bus", "truck"])
def test_all_intrusions_one_second_without_rider_exemption(label):
    engine, config = RuleEngine(), cfg(target="all", duration=1)
    subject = Track("object", label, (0.4, 0.2, 0.5, 0.6))
    assert label in REGISTRY["intrusion"].required_labels(config.params)
    assert engine.process("cam", config, [ZONE], [subject], 0) == []
    assert engine.process("cam", config, [ZONE], [subject], 0.99) == []
    result = engine.process("cam", config, [ZONE], [subject], 1)
    assert len(result) == 1 and result[0].details["object_label"] == label
    assert engine.process("cam", config, [ZONE], [subject], 2) == []
    engine.process("cam", config, [ZONE], [], 2.5)
    assert engine.process("cam", config, [ZONE], [subject], 3) == []
    assert len(engine.process("cam", config, [ZONE], [subject], 4)) == 1


def test_one_second_dwell_resets_outside_and_person_mode_preserves_scope():
    engine, config = RuleEngine(), cfg(target="all", duration=1)
    engine.process("cam", config, [ZONE], [person()], 0)
    engine.process("cam", config, [ZONE], [], 0.9)
    assert engine.process("cam", config, [ZONE], [person()], 1) == []
    assert len(engine.process("cam", config, [ZONE], [person()], 2)) == 1
    people_only = cfg(target="person", duration=1)
    assert engine.process("other", people_only, [ZONE], [car()], 0) == []
    assert engine.process("other", people_only, [ZONE], [car()], 1) == []


def test_camera_state_is_isolated():
    engine, config = RuleEngine(), cfg(duration=2)
    engine.process("a", config, [ZONE], [person()], 0)
    assert engine.process("b", config, [ZONE], [person()], 2) == []
    assert len(engine.process("a", config, [ZONE], [person()], 2)) == 1


def test_config_version_resets_observations():
    engine, config = RuleEngine(), cfg(duration=2)
    engine.process("cam", config, [ZONE], [person()], 0)
    config.version = 2
    assert engine.process("cam", config, [ZONE], [person()], 2) == []


def test_parking_motion_resets_timer():
    engine, config = RuleEngine(), cfg("illegal_parking", duration=3)
    for t in (0, 1, 2):
        assert engine.process("cam", config, [ZONE], [car()], t) == []
    assert engine.process("cam", config, [ZONE], [car(0.6)], 3) == []
    for t in (4, 5):
        assert engine.process("cam", config, [ZONE], [car(0.6)], t) == []
    assert len(engine.process("cam", config, [ZONE], [car(0.6)], 6)) == 1


def test_wrong_way_requires_direction_and_movement():
    zone = {**ZONE, "kind": "lane", "direction": [[0, 0.5], [1, 0.5]]}
    engine, config = RuleEngine(), cfg("wrong_way")
    engine.process("cam", config, [zone], [car(0.7)], 0)
    assert engine.process("cam", config, [zone], [car(0.69)], 1) == []
    assert len(engine.process("cam", config, [zone], [car(0.5)], 2)) == 1
    engine.clear_camera("cam")
    engine.process("cam", config, [zone], [car(0.2)], 3)
    assert engine.process("cam", config, [zone], [car(0.5)], 4) == []


def test_lpr_consensus_never_invents_characters():
    engine, config = RuleEngine(), cfg("lpr", consensus=3)
    assert engine.process("cam", config, [ZONE], [car(plate="")], 0) == []
    assert engine.process("cam", config, [ZONE], [car(plate="30A-123.45")], 1) == []
    assert engine.process("cam", config, [ZONE], [car(plate="30A-123.45")], 2) == []
    result = engine.process("cam", config, [ZONE], [car(plate="30A-123.45")], 3)
    assert len(result) == 1 and result[0].plate == "30A12345"


def test_schedule_overnight_uses_start_weekday():
    schedule = [{"days": [1], "start": "22:00", "end": "06:00"}]

    def local_iso(value):
        return datetime.fromisoformat(value + "+07:00").timestamp()

    assert in_schedule(schedule, local_iso("2026-11-30T23:00:00"))
    assert in_schedule(schedule, local_iso("2026-12-01T05:59:00"))
    assert not in_schedule(schedule, local_iso("2026-12-01T06:00:00"))
    assert not in_schedule(schedule, local_iso("2026-12-01T23:00:00"))


@pytest.mark.parametrize(
    "points", [[[0, 0], [1, 1], [0, 1], [1, 0]], [[0, 0], [0.5, 0.5], [1, 1]], [[0, 0], [1, 0], [2, 1]]]
)
def test_invalid_zone_geometry(points):
    with pytest.raises(ValidationError):
        Zone(id="z", name="Invalid", points=points)
