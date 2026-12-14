import csv
import hashlib
import json
import logging
import threading
import time
from collections import deque
from contextlib import contextmanager

from sqlalchemy import select, update

from .benchmark import BenchRecorder
from .core.rules import RuleEngine, in_schedule
from .db import Camera, Event, ExportJob, ModuleConfig, User, uid
from .evidence import ClipRecorder
from .gateway import Gateway
from .inference import CentroidTracker, OnnxDetectors, PlateReader, YoloOnnx, associate_riders
from .media import capture_args
from .modules import REGISTRY
from .preview import PreviewMetrics
from .services import event_query
from .telegram import TelegramDispatcher, enqueue
from .video import VideoHub, demo_frame, jpeg

log = logging.getLogger(__name__)


def safe_csv(value):
    value = str(value if value is not None else "")
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


class Runtime:
    def __init__(self, db, settings, vault):
        self.db, self.settings, self.vault = db, settings, vault
        self.gateway = Gateway(settings, db, vault)
        self.hub = VideoHub(settings.capture_limit)
        self.preview = PreviewMetrics()
        self.lock = threading.RLock()
        self.worker_lock = threading.Lock()
        self.clips = ClipRecorder(db, settings.data_dir / "evidence")
        self.telegram = TelegramDispatcher(db, vault, settings.data_dir / "evidence")
        self.rules = RuleEngine()
        self.status = {}
        self.overlay = {}
        self.signatures = {}
        self.trackers = {}
        self.last_frame = {}
        self.next_at = {}
        self.cadence = {}
        self.bench = BenchRecorder(settings)
        self.open_events = {}
        self.last_loop = 0.0
        self.did_work = False
        self.cursor = 0
        self.detector = None
        self.plates = None
        self.models_attempted = False
        self.ocr_attempted = False
        self.ocr_error = "Chưa cấu hình OCR; nhận diện người/xe không cần OCR"
        self.model_error = "Chưa cấu hình model ONNX; AI thật chưa sẵn sàng"
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="ai-worker")
        self.export_dir = settings.data_dir / "exports"
        self.export_dir.mkdir(exist_ok=True)

    def start(self):
        self.clips.recover()
        self.telegram.start()
        with self.db.session() as session:
            session.execute(update(ExportJob).where(ExportJob.status == "running").values(status="pending"))
            # Runtime state does not survive an outage; do not silently keep events open forever.
            for pending in session.scalars(select(Event).where(Event.end.is_(None))):
                pending.end = pending.details.get("observed_at", pending.start)
        self.thread.start()

    def load_models(self, needs_ocr=False):
        if not self.models_attempted:
            self.models_attempted = True
            try:
                if self.settings.detector_config:
                    self.detector = OnnxDetectors(self.settings.detector_config, self.settings.provider)
                elif self.settings.detector_model:
                    self.detector = YoloOnnx(self.settings.detector_model, self.settings.provider)
                if self.detector:
                    self.model_error = ""
            except Exception as error:
                self.model_error = (
                    "Không nạp được detector (" + type(error).__name__ + "). Kiểm tra ONNX, cấu hình và CUDA/cuDNN."
                )
                log.warning(self.model_error)
        # OCR is optional and isolated: its failure must not disable person/vehicle detection.
        if needs_ocr and self.detector and not self.ocr_attempted:
            self.ocr_attempted = True
            if all((self.settings.plate_model, self.settings.ocr_model, self.settings.ocr_config)):
                try:
                    self.plates = PlateReader(self.settings)
                    self.ocr_error = ""
                except Exception as error:
                    self.ocr_error = "Không nạp được OCR (" + type(error).__name__ + ")"

    def run(self):
        while not self.stop.is_set():
            self.last_loop = time.time()
            try:
                self.tick()
                self.run_export()
            except Exception:
                log.exception("Worker gặp lỗi; giữ tiến trình và thử chu kỳ tiếp theo")
            # Latest-frame scheduling follows each source; no fixed 10/15 FPS worker ceiling.
            self.stop.wait(0 if self.did_work else 0.01)

    def tick(self):
        with self.worker_lock, self.lock:
            self.did_work = False
            self.hub.reap()
            self._tick()
            self.clips.flush()

    @contextmanager
    def outside_lock(self):
        """Only the serialized worker calls this while owning the runtime lock once."""
        self.lock.release()
        try:
            yield
        finally:
            self.lock.acquire()

    def current(self, camera, configs, frame):
        with self.db.session() as session:
            saved = session.get(Camera, camera.id)
            if not saved or not saved.enabled or saved.version != camera.version:
                return False
            for config in configs:
                saved_config = session.get(ModuleConfig, (camera.id, config.module))
                if not saved_config or saved_config.version != config.version:
                    return False
        if camera.source_kind == "demo":
            return True
        with self.hub.lock:
            source = self.hub.sources.get(camera.id + ":analysis")
            return bool(
                source
                and not source.stop.is_set()
                and not source.paused
                and not source.restart.is_set()
                and source.generation == frame.generation
                and source.source_id == frame.source_id
            )

    def invalidate(self, camera_id):
        with self.lock:
            with self.hub.lock:
                for key, source in self.hub.sources.items():
                    if key.startswith(camera_id + ":"):
                        source.stop.set()
            self.rules.clear_camera(camera_id)
            self.finish_events(camera_id, time.time())
            for store in (self.status, self.overlay, self.signatures, self.trackers, self.last_frame, self.next_at):
                store.pop(camera_id, None)
            self.clips.flush(camera_id=camera_id)
            self.cadence.pop(camera_id, None)
            self.bench.close_camera(camera_id)
        self.hub.invalidate(camera_id)

    def _tick(self):
        with self.db.session() as session:
            cameras = session.scalars(select(Camera).order_by(Camera.id)).all()
            all_configs = session.scalars(select(ModuleConfig)).all()
        present = {camera.id for camera in cameras}
        for missing in set(self.status) - present:
            self.invalidate(missing)
        # Rotate inference order among cameras. Capture slots remain explicitly bounded.
        if cameras:
            offset = self.cursor % len(cameras)
            cameras = cameras[offset:] + cameras[:offset]
            self.cursor += 1
        for camera in cameras:
            configs = [m for m in all_configs if m.camera_id == camera.id]
            signature = (camera.version, tuple((m.module, m.version) for m in configs))
            if signature != self.signatures.get(camera.id):
                self.rules.clear_camera(camera.id)
                self.finish_events(camera.id, time.time())
                self.trackers.pop(camera.id, None)
                self.signatures[camera.id] = signature
            states = {}
            for config in configs:
                error = ""
                if camera.enabled and camera.source_kind != "demo" and config.enabled:
                    with self.outside_lock():
                        self.load_models(needs_ocr=config.module == "lpr")
                    if self.detector is None:
                        error = self.model_error
                    elif config.module == "lpr" and self.plates is None:
                        error = self.ocr_error
                    elif isinstance(self.detector, OnnxDetectors) and not (
                        REGISTRY[config.module].supports_labels(self.detector.labels, config.params)
                    ):
                        error = "Model không có lớp đối tượng mà module cần"
                states[config.module] = {
                    "saved_version": config.version,
                    "applied_version": config.version if not error else 0,
                    "state": "error"
                    if error
                    else "disabled"
                    if not camera.enabled or not config.enabled
                    else "outside_schedule"
                    if not in_schedule(config.schedule, time.time())
                    else "applied",
                    "error": error,
                }
            previous_status = self.status.get(camera.id, {})
            self.status[camera.id] = {
                **previous_status,
                "camera_version": camera.version,
                "modules": states,
                "source": "disabled"
                if not camera.enabled
                else "simulated"
                if camera.source_kind == "demo"
                else previous_status.get("source", "idle"),
                "last_frame_at": previous_status.get("last_frame_at"),
                "error": previous_status.get("error", "") if camera.enabled else "",
            }
            now = time.time()
            monotonic = time.monotonic()
            if monotonic < self.next_at.get(camera.id, 0):
                continue
            self.next_at[camera.id] = monotonic + 1 / camera.fps if camera.fps > 0 else monotonic
            active = [m for m in configs if camera.enabled and m.enabled and states[m.module]["state"] == "applied"]
            if not active:
                self.cadence.pop(camera.id, None)
                self.status[camera.id].pop("cadence", None)
                captured = self.hub.statistics(camera.id)
                viewing = any(c.get("render_fps", 0) > 0 for c in self.preview.statistics(camera.id)["clients"])
                self.status[camera.id].update(
                    source="disabled"
                    if not camera.enabled
                    else "simulated"
                    if camera.source_kind == "demo"
                    else "online"
                    if viewing or (captured.get("frame_age_ms") is not None and captured["frame_age_ms"] < 2000)
                    else "idle",
                    last_frame_at=now - captured["frame_age_ms"] / 1000
                    if captured.get("frame_age_ms") is not None
                    else None,
                    error="",
                )
                if not camera.enabled:
                    # API invalidation joins outside the runtime lock; this path
                    # also handles direct DB changes without a blocking join.
                    with self.hub.lock:
                        for key, source in self.hub.sources.items():
                            if key.startswith(camera.id + ":"):
                                source.stop.set()
                self.rules.clear_camera(camera.id)
                self.overlay.pop(camera.id, None)
                if camera.id in self.clips.sources:
                    self.clips.flush(camera_id=camera.id)
                self.finish_events(camera.id, now)
                continue
            if self.gateway.pending(camera):
                self.status[camera.id]["source"] = "connecting"
                continue
            started, started_mono = time.time(), time.monotonic()
            if camera.source_kind == "demo":
                frame, tracks = demo_frame(now)
            else:
                with self.db.session() as session:
                    args = capture_args(camera, session, self.vault, self.gateway)
                frame, error = self.hub.get(camera.id + ":analysis", *args)
                playback = self.hub.playback(camera.id) if camera.source_kind == "file" else None
                if playback:
                    self.status[camera.id]["playback"] = playback
                    if playback["state"] == "paused" or (
                        playback["state"] == "ended"
                        and (
                            frame is None
                            or self.last_frame.get(camera.id) == (frame.generation, frame.sequence, frame.source_id)
                        )
                    ):
                        self.status[camera.id]["source"] = playback["state"]
                        self.status[camera.id].pop("cadence", None)
                        self.cadence.pop(camera.id, None)
                        self.clips.flush(camera_id=camera.id)
                        self.rules.clear_camera(camera.id)
                        self.overlay.pop(camera.id, None)
                        self.finish_events(camera.id, now)
                        continue
                if frame is None:
                    self.status[camera.id].update(source="connecting", error=error)
                    self.status[camera.id].pop("cadence", None)
                    self.cadence.pop(camera.id, None)
                    self.trackers.pop(camera.id, None)
                    self.clips.flush(camera_id=camera.id)
                    self.overlay.pop(camera.id, None)
                    self.rules.clear_camera(camera.id)
                    self.finish_events(camera.id, now)
                    continue
                frame_key = (frame.generation, frame.sequence, frame.source_id)
                previous = self.last_frame.get(camera.id)
                if previous and (frame.generation != previous[0] or frame.source_id != previous[2]):
                    self.rules.clear_camera(camera.id)
                    self.finish_events(camera.id, frame.timestamp)
                    self.trackers.pop(camera.id, None)
                    self.clips.flush(camera_id=camera.id)
                    self.cadence.pop(camera.id, None)
                if frame_key == previous:
                    self.status[camera.id].update(source="online", last_frame_at=frame.timestamp)
                    continue
                self.last_frame[camera.id] = frame_key
                with self.hub.lock:
                    source = self.hub.sources.get(camera.id + ":analysis")
                if source:
                    self.clips.watch(camera.id, source)
                try:
                    with self.outside_lock():
                        detections = (
                            self.detector.detect(
                                frame.image,
                                set().union(*(REGISTRY[m.module].required_labels(m.params) for m in active)),
                            )
                            if isinstance(self.detector, OnnxDetectors)
                            else self.detector.detect(frame.image)
                        )
                    if not self.current(camera, active, frame):
                        continue
                    tracks = self.trackers.setdefault(camera.id, CentroidTracker()).update(detections, frame.timestamp)
                    associate_riders(tracks)
                    if any(m.module == "lpr" for m in active):
                        # Bound burst OCR work per frame; rotate tracks on subsequent frames.
                        vehicles = [t for t in tracks if t.label in {"car", "motorcycle", "truck", "bus"}]
                        if vehicles and self.plates:
                            vehicle = vehicles[frame.sequence % len(vehicles)]
                            with self.outside_lock():
                                vehicle.plate = self.plates.read(frame.image, vehicle)
                            if not self.current(camera, active, frame):
                                continue
                except Exception as error:
                    self.status[camera.id].update(source="online", error="Suy luận lỗi: " + type(error).__name__)
                    self.overlay.pop(camera.id, None)
                    self.rules.clear_camera(camera.id)
                    self.finish_events(camera.id, now)
                    continue
            cadence = self.cadence.setdefault(
                camera.id,
                {
                    "times": deque(maxlen=120),
                    "latencies": deque(maxlen=120),
                    "skipped_frames": 0,
                    "last_sequence": None,
                    "generation": frame.generation,
                },
            )
            if cadence["last_sequence"] is not None and cadence["generation"] == frame.generation:
                cadence["skipped_frames"] += max(0, frame.sequence - cadence["last_sequence"] - 1)
            cadence["last_sequence"], cadence["generation"] = frame.sequence, frame.generation
            cadence["times"].append(started_mono)
            times = cadence["times"]
            while times and started_mono - times[0] > 5:
                times.popleft()
            measured = (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 and times[-1] > times[0] else None
            source_stats = self.hub.statistics(camera.id)
            if frame.source_id:
                cadence["latencies"].append(self.detector.last_ms if hasattr(self.detector, "last_ms") else None)
            observed = sorted(x for x in cadence["latencies"] if x is not None)
            timing = {
                **source_stats,
                "inference_p50_ms": round(observed[(len(observed) - 1) // 2], 2) if observed else None,
                "inference_p95_ms": round(observed[(95 * len(observed) - 1) // 100], 2) if observed else None,
                "ai_fps": measured,
                "target_fps": camera.fps or None,
                "fps_mode": "source" if camera.fps == 0 else "limit",
                "skipped_frames": cadence["skipped_frames"],
            }
            self.status[camera.id].update(
                source="simulated" if camera.source_kind == "demo" else "online",
                last_frame_at=frame.timestamp,
                error="",
                cadence=timing,
            )
            self.overlay[camera.id] = {
                "camera_id": camera.id,
                "timestamp": frame.timestamp,
                "sequence": frame.sequence,
                "generation": frame.generation,
                "source_id": frame.source_id,
                "position": frame.position,
                "simulated": camera.source_kind == "demo",
                "inference_ms": round(getattr(self.detector, "last_ms", 0), 2),
                "tracks": [
                    {
                        "id": t.id,
                        "label": t.label,
                        "box": t.box,
                        "confidence": t.confidence,
                        "plate": t.plate,
                        "attributes": t.attributes,
                    }
                    for t in tracks
                ],
            }
            if camera.source_kind == "demo":
                with self.outside_lock():
                    self.clips.observe(camera.id, frame)
                if not self.current(camera, active, frame):
                    self.clips.flush(camera_id=camera.id)
                    continue
            self.did_work = True
            self.bench.frame(
                camera,
                signature,
                frame,
                tracks,
                started,
                started_mono,
                (time.monotonic() - started_mono) * 1000,
                timing,
                active,
                getattr(self.detector, "last_ms", 0),
            )
            cancelled = False
            for config in active:
                for signal in self.rules.process(camera.id, config, camera.zones, tracks, frame.timestamp):
                    self.store_event(camera, config, signal, frame)
                    if not self.current(camera, active, frame):
                        cancelled = True
                        break
                if cancelled:
                    break
            if cancelled:
                continue
            # Outside-schedule/disabled modules must not keep old rule state alive.
            for config in configs:
                if config not in active:
                    self.rules.process(camera.id, config, camera.zones, [], frame.timestamp)
            self.finish_events(camera.id, frame.timestamp)
            self.overlay[camera.id]["events"] = [
                {"id": event_id, "track_id": key[2], "module": key[1], "zone_id": key[3]}
                for key, (event_id, _, _) in self.open_events.items()
                if key[0] == camera.id
            ]

    def store_event(self, camera, config, signal, frame):
        confirmed = time.time()
        key = (camera.id, config.module, signal.track_id, signal.zone_id)
        raw_key = "|".join(map(str, (*key, signal.start, config.version, camera.version)))
        dedup = hashlib.sha256(raw_key.encode()).hexdigest()
        event_id = uid()
        image_name = event_id + ".jpg"
        image_path = self.settings.data_dir / "evidence" / image_name
        with self.outside_lock():
            try:
                image_path.write_bytes(jpeg(frame))
            except OSError:
                image_name = ""
        if not self.current(camera, [config], frame):
            image_path.unlink(missing_ok=True)
            return
        with self.db.session() as session:
            current = session.get(Camera, camera.id)
            if not current or not current.enabled or current.version != camera.version:
                image_path.unlink(missing_ok=True)
                return
            current_config = session.get(ModuleConfig, (camera.id, config.module))
            if not current_config or not current_config.enabled or current_config.version != config.version:
                image_path.unlink(missing_ok=True)
                return
            if session.scalar(select(Event.id).where(Event.dedup_key == dedup)):
                image_path.unlink(missing_ok=True)
                return
            event = Event(
                id=event_id,
                dedup_key=dedup,
                camera_id=camera.id,
                camera_name=camera.name,
                module=config.module,
                event_type=signal.event_type,
                severity=config.params.get("severity", "medium"),
                start=signal.start,
                end=frame.timestamp if signal.event_type == "plate_read" else None,
                is_test=camera.source_kind == "demo" or config.test_mode,
                plate=signal.plate,
                original_plate=signal.plate,
                image=image_name,
                config_version=config.version,
                details={
                    **signal.details,
                    "track_id": signal.track_id,
                    "zone_id": signal.zone_id,
                    "camera_version": camera.version,
                    "source": camera.source_kind,
                    "video_position": frame.position,
                    "video_generation": frame.generation,
                    "evidence": "ready" if image_name else "error",
                    "ai": getattr(
                        self.detector, "info", {"source": "simulated" if camera.source_kind == "demo" else "external"}
                    )
                    if camera.source_kind != "demo"
                    else {"source": "simulated"},
                    "detections": self.overlay.get(camera.id, {}).get("tracks", [])[:100],
                    "inference_ms": self.overlay.get(camera.id, {}).get("inference_ms"),
                    "observed_at": frame.timestamp,
                    "confirmed_epoch_s": confirmed,
                    "cadence": self.status.get(camera.id, {}).get("cadence", {}),
                    "source_frame_index": frame.source_frame_index,
                    "source_sequence": frame.sequence,
                },
            )
            session.add(event)
            session.flush()
            enqueue(session, event)
        self.bench.event(camera.id, event_id, frame, time.time(), confirmed)
        if frame.source_id:
            with self.outside_lock():
                self.clips.seed(camera.id, frame)
        self.clips.request(event_id, camera.id, frame.timestamp, frame)
        if signal.event_type != "plate_read":
            self.open_events[key] = (event_id, signal.start, frame.timestamp)

    def finish_events(self, camera_id, timestamp):
        expired = []
        for key, (event_id, since, last_observed) in list(self.open_events.items()):
            state = self.rules.states.get(key)
            if key[0] == camera_id and (state is None or state["since"] != since):
                expired.append((key, event_id, last_observed))
            elif key[0] == camera_id:
                self.open_events[key] = (event_id, since, state["last"])
        if expired:
            with self.db.session() as session:
                for key, event_id, last_observed in expired:
                    event = session.get(Event, event_id)
                    if event:
                        event.end = last_observed
                    self.open_events.pop(key, None)

    def run_export(self):
        with self.db.session() as session:
            job = session.scalar(
                select(ExportJob).where(ExportJob.status == "pending").order_by(ExportJob.created).limit(1)
            )
            if not job:
                return
            job.status = "running"
            job_id = job.id
        try:
            with self.db.session() as session:
                job = session.get(ExportJob, job_id)
                user = session.get(User, job.user_id)
                if not user or not user.active:
                    raise ValueError("Tài khoản không còn hiệu lực")
                count = 0
                destination = self.export_dir / (job.id + ".csv")
                temporary = destination.with_suffix(".tmp")
                with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(
                        [
                            "ID",
                            "Camera",
                            "Module",
                            "Start (UTC epoch)",
                            "Plate",
                            "Review",
                            "Test",
                            "Note",
                            "Label",
                            "Confidence",
                            "Relation",
                            "Video position (s)",
                            "Inference (ms)",
                            "AI metadata (JSON)",
                        ]
                    )
                    for event in session.scalars(
                        event_query(user, job.filters).order_by(Event.start).execution_options(yield_per=500)
                    ):
                        writer.writerow(
                            [
                                safe_csv(v)
                                for v in [
                                    event.id,
                                    event.camera_name,
                                    event.module,
                                    event.start,
                                    event.plate,
                                    event.review,
                                    event.is_test,
                                    event.note,
                                    event.details.get("label", ""),
                                    event.details.get("confidence", ""),
                                    event.details.get("relation", ""),
                                    event.details.get("video_position", ""),
                                    event.details.get("inference_ms", ""),
                                    json.dumps(event.details.get("ai", {}), ensure_ascii=False),
                                ]
                            ]
                        )
                        count += 1
                        if count >= 100000:
                            raise ValueError("Quá 100.000 sự kiện; chọn khoảng thời gian nhỏ hơn")
                temporary.replace(destination)
                job.status = "done"
        except Exception as error:
            with self.db.session() as session:
                job = session.get(ExportJob, job_id)
                job.status = "error"
                job.error = (
                    str(error)
                    if isinstance(error, ValueError)
                    else "Không tạo được tệp; kiểm tra dung lượng và quyền ghi"
                )

    def close(self):
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout=12)
        self.gateway.close()
        self.hub.close()
        self.bench.close()
        self.clips.close()
        self.telegram.close()
