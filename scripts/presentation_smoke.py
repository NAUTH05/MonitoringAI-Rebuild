"""Read-only local preflight. Optional authenticated worker check, never sends alerts."""

import argparse
import getpass
import json
import sqlite3
import sys
from pathlib import Path

import cv2
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_monitoring.evidence import evidence_path  # noqa: E402
from ai_monitoring.schemas import Zone  # noqa: E402


def check(ok, label):
    if not ok:
        raise SystemExit("FAIL " + label)
    print("OK", label)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=8100)
    p.add_argument("--data-dir", type=Path, default=ROOT / "var")
    p.add_argument("--camera-id", action="append")
    p.add_argument("--username", help="Prompt privately for a local account password to check live workers")
    args = p.parse_args()
    folder = args.data_dir.resolve()
    with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=10, trust_env=False) as client:
        check(client.get("/api/health").json().get("status") == "ok", "API")
        check('id="root"' in client.get("/").text, "Dashboard")
        if args.username:
            login = client.post("/api/auth/login", json={"username": args.username, "password": getpass.getpass()})
            check(login.is_success, "Login")
            try:
                system = client.get("/api/system").raise_for_status().json()
                for key in ["worker_online", "telegram_worker_online"]:
                    check(system.get(key), key)
                check(system["model"]["detector_loaded"], "ONNX")
                if system.get("gateway", {}).get("enabled"):
                    check(system["gateway"]["ready"], "go2rtc")
                for cid in args.camera_id or []:
                    cam = system["cameras"].get(cid, {})
                    check(
                        cam.get("source") == "online"
                        and cam["modules"]["intrusion"]["state"] == "applied"
                        and (cam.get("cadence", {}).get("ai_fps") or 0) > 0,
                        cid + " active",
                    )
            finally:
                client.post("/api/auth/logout", headers={"X-CSRF-Token": login.json()["csrf"]})
        else:
            print("Workers NOT MEASURED (use --username for authenticated checks)")
    db = sqlite3.connect((folder / "monitoring.db").as_uri() + "?mode=ro", uri=True)
    rows = db.execute("""SELECT c.id,c.zones,m.zone_ids,c.version,m.version FROM cameras c JOIN module_configs m
    ON c.id=m.camera_id WHERE c.enabled=1 AND c.source_kind!='demo' AND m.enabled=1 AND m.module='intrusion'""").fetchall()
    selected = set(args.camera_id or [r[0] for r in rows])
    check(selected and selected <= {r[0] for r in rows}, "Enabled intrusion sources")
    for cid, zones, ids, version, module in rows:
        if cid not in selected:
            continue
        valid = {z.id for z in map(Zone.model_validate, json.loads(zones)) if z.kind in ("polygon", "lane")}
        ids = json.loads(ids)
        check(ids and set(ids) <= valid, f"{cid} camera v{version}, intrusion v{module}, ROI {ids}")
        saved = db.execute(
            """SELECT e.image,c.path,e.id FROM events e JOIN evidence_clips c ON e.id=c.event_id
        WHERE e.camera_id=? AND e.module='intrusion' AND e.clip_status='ready' AND e.is_test=0
        AND e.config_version=? AND json_extract(e.details,'$.camera_version')=? ORDER BY e.start DESC LIMIT 1""",
            (cid, module, version),
        ).fetchone()
        check(saved, cid + " existing evidence for this configuration")
        photo, clip, eid = saved
        path = evidence_path(folder / "evidence", photo, 10 * 1024**2)
        check(cv2.imread(str(path)) is not None, eid + " JPEG")
        cap = cv2.VideoCapture(str(evidence_path(folder / "evidence", clip, 45 * 1024**2)))
        try:
            check(
                cap.isOpened() and cap.read()[0] and cap.get(cv2.CAP_PROP_FRAME_COUNT) > 1,
                eid + " MP4 " + str(cap.get(cv2.CAP_PROP_FPS)) + " fps",
            )
        finally:
            cap.release()
    db.close()


if __name__ == "__main__":
    main()
