from .intrusion import Intrusion
from .lpr import LicensePlate
from .objects import Objects
from .parking import Parking
from .wrong_way import WrongWay

REGISTRY = {rule.name: rule for rule in (Objects(), Intrusion(), Parking(), WrongWay(), LicensePlate())}


def ensure_module_configs(database):
    """Add newly registered modules disabled; preserve all existing camera configurations."""
    from sqlalchemy import select

    from ..db import Camera, ModuleConfig

    with database.session() as db:
        for camera in db.scalars(select(Camera)):
            camera_id = camera.id
            for name, rule in REGISTRY.items():
                if not db.get(ModuleConfig, (camera_id, name)):
                    db.add(
                        ModuleConfig(
                            camera_id=camera_id,
                            module=name,
                            test_mode=camera.source_kind == "demo",
                            params=rule.Params().model_dump(),
                        )
                    )
