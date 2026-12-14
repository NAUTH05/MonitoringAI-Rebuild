"""Copy only selected camera, ROI and module settings from read-only SQLite into a NEW local QA directory."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_monitoring.app import create_app  # noqa: E402
from ai_monitoring.db import Camera, ModuleConfig, VideoAsset  # noqa: E402
from ai_monitoring.schemas import Zone  # noqa: E402
from ai_monitoring.security import Vault  # noqa: E402
from ai_monitoring.settings import Settings  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("cameras", nargs="+")
    parser.add_argument("--ai", action="store_true")
    parser.add_argument("--source-root", type=Path, default=ROOT)
    args = parser.parse_args()
    out = args.directory.resolve()
    if not out.is_relative_to(ROOT / "output"):
        parser.error("Choose a new directory under output/")
    out.mkdir(parents=True, exist_ok=False)
    source = ROOT / "var"
    if not (source / "secret.key").is_file():
        parser.error("Missing local vault")
    old = Vault(source)
    db = sqlite3.connect((source / "monitoring.db").as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    app = create_app(
        Settings(data_dir=out, database_url="sqlite:///" + (out / "monitoring.db").as_posix(), start_worker=False)
    )
    vault = app.state.vault
    meta = {
        "ai": args.ai,
        "capture_limit": 2,
        "provider": "CUDAExecutionProvider",
        "cameras": [],
        "sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        if args.source_root.resolve() == ROOT
        else (args.source_root / "revision.txt").read_text().strip(),
    }
    with app.state.db.session() as session:
        for cid in args.cameras:
            row = db.execute("SELECT * FROM cameras WHERE id=? AND enabled=1", (cid,)).fetchone()
            if not row or row["source_kind"] not in ("file", "rtsp"):
                parser.error("Select an enabled file or RTSP camera")
            camera = dict(row)
            camera["zones"] = json.loads(camera["zones"])
            zones = {z.id: z for z in map(Zone.model_validate, camera["zones"])}
            mod = dict(
                db.execute("SELECT * FROM module_configs WHERE camera_id=? AND module='intrusion'", (cid,)).fetchone()
            )
            for key in ("params", "schedule", "zone_ids"):
                mod[key] = json.loads(mod[key])
            if args.ai and (
                not mod["enabled"]
                or not mod["zone_ids"]
                or any(z not in zones or zones[z].kind not in ("polygon", "lane") for z in mod["zone_ids"])
            ):
                parser.error("Save the intrusion polygon and enable the module in Dashboard first")
            mod["enabled"] = args.ai
            info = {
                "id": cid,
                "kind": camera["source_kind"],
                "zones": camera["zones"],
                "version": camera["version"],
                "fps_limit": camera["fps"],
                "intrusion": mod,
            }
            if camera["source_kind"] == "file":
                cfg = json.loads(old.decrypt(camera["main_secret"]))
                asset = dict(db.execute("SELECT * FROM video_assets WHERE id=?", (cfg["video_id"],)).fetchone())
                path = Path(old.decrypt(asset["path_secret"]))
                cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
                try:
                    ok, image = cap.read()
                    if not ok or image.shape[:2] != (asset["height"], asset["width"]):
                        parser.error("Video dimensions differ from saved asset")
                    info.update(
                        cfg,
                        width=asset["width"],
                        height=asset["height"],
                        fps=asset["fps"],
                        codec=int(cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, "little").decode("ascii"),
                    )
                finally:
                    cap.release()
                with path.open("rb") as f:
                    info["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
                asset["path_secret"] = vault.encrypt(str(path))
                session.merge(VideoAsset(**asset))
            for key in ("main_secret", "sub_secret"):
                camera[key] = vault.encrypt(old.decrypt(camera[key]))
            session.add(Camera(**camera))
            session.add(ModuleConfig(**mod))
            meta["cameras"].append(info)
    db.close()
    app.state.runtime.close()
    app.state.db.engine.dispose()
    (out / "experiment.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf8")
    print("Prepared", out.name, args.cameras, "AI", args.ai)


if __name__ == "__main__":
    main()
