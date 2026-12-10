"""Optional ONNX adapters. Weights are supplied explicitly, never fetched implicitly."""

import ast
import hashlib
import json
import os
import time
from pathlib import Path

import cv2
import numpy as np

from .core.geometry import distance
from .core.types import Track

COCO = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
VEHICLES = {"bicycle", "motorcycle", "car", "bus", "truck"}
_DLL_DIRECTORIES = []
_CUDA_PRELOADED = False


def preload_cuda(ort):
    """Keep NVIDIA wheel bins available for cuDNN sublibraries loaded lazily on Windows."""
    global _CUDA_PRELOADED
    if _CUDA_PRELOADED:
        return
    if os.name == "nt":
        root = Path(ort.__file__).resolve().parent.parent / "nvidia"
        bins = [
            root / name / "bin"
            for name in ("cudnn", "cublas", "cuda_runtime", "cuda_nvrtc", "nvjitlink", "cufft", "curand")
            if (root / name / "bin").is_dir()
        ]
        if bins:
            os.environ["PATH"] = os.pathsep.join(map(str, bins)) + os.pathsep + os.environ.get("PATH", "")
            _DLL_DIRECTORIES.extend(os.add_dll_directory(str(directory)) for directory in bins)
    if hasattr(ort, "preload_dlls"):
        ort.preload_dlls()
    _CUDA_PRELOADED = True


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def session_for(path, provider, gpu_memory_mb=384, threads=2):
    import onnxruntime as ort

    if provider not in ort.get_available_providers():
        raise ValueError("Execution provider yêu cầu không khả dụng")
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    if profile_dir := os.getenv("CAMAI_ONNX_PROFILE_DIR"):
        Path(profile_dir).mkdir(parents=True, exist_ok=True)
        options.enable_profiling = True
        options.profile_file_prefix = str(Path(profile_dir) / Path(path).stem)
    providers = [provider]
    if provider == "CUDAExecutionProvider":
        preload_cuda(ort)
        providers = [
            (
                provider,
                {
                    "device_id": 0,
                    "gpu_mem_limit": gpu_memory_mb * 1024**2,
                    "arena_extend_strategy": "kSameAsRequested",
                    "cudnn_conv_algo_search": "HEURISTIC",
                    "cudnn_conv_use_max_workspace": "0",
                    "do_copy_in_default_stream": "1",
                },
            )
        ]
    session = ort.InferenceSession(str(Path(path)), sess_options=options, providers=providers)
    if provider not in session.get_providers():
        raise ValueError("Không khởi tạo được provider yêu cầu; không tự chuyển sang CPU")
    session.disable_fallback()
    return session


class YoloOnnx:
    def __init__(
        self,
        path,
        provider,
        labels=None,
        *,
        class_map=None,
        confidence=0.35,
        iou=0.45,
        size=640,
        gpu_memory_mb=384,
        threads=2,
        expected_classes=None,
    ):
        self.session = session_for(path, provider, gpu_memory_mb, threads)
        if len(self.session.get_inputs()) != 1 or len(self.session.get_outputs()) != 1:
            raise ValueError("Detector cần một input và một output YOLO raw")
        self.input = self.session.get_inputs()[0]
        shape = self.input.shape
        if (
            len(shape) != 4
            or shape[0] not in (1, "batch", "batch_size", None)
            or shape[1] != 3
            or self.input.type not in {"tensor(float)", "tensor(float16)"}
        ):
            raise ValueError("Detector cần RGB NCHW batch 1, FP32/FP16")
        self.height = shape[2] if isinstance(shape[2], int) else size
        self.width = shape[3] if isinstance(shape[3], int) else size
        if not (32 <= self.width <= 1280 and 32 <= self.height <= 1280):
            raise ValueError("Kích thước đầu vào ngoài ngân sách 32..1280")
        self.size = self.height
        self.dtype = np.float16 if self.input.type == "tensor(float16)" else np.float32
        metadata = self.session.get_modelmeta().custom_metadata_map
        names = ast.literal_eval(metadata["names"]) if metadata.get("names") else None
        if isinstance(names, list):
            names = dict(enumerate(names))
        if names is not None and not isinstance(names, dict):
            raise ValueError("Metadata names không hợp lệ")
        self.class_count = len(names) if names else expected_classes
        self.labels = (
            labels
            if labels is not None
            else (
                {
                    int(k): (class_map or {}).get(v, v)
                    for k, v in names.items()
                    if v in (class_map or set(COCO.values()))
                }
                if names
                else COCO.copy()
            )
        )
        if not self.labels or (class_map and set(class_map) - set((names or {}).values())):
            raise ValueError("Ánh xạ lớp không khớp metadata model")
        self.confidence, self.iou = confidence, iou
        self.info = {
            "file": Path(path).name,
            "sha256": file_hash(path),
            "bytes": Path(path).stat().st_size,
            "provider": provider,
            "provider_options": self.session.get_provider_options().get(provider, {})
            if hasattr(self.session, "get_provider_options")
            else {},
            "input": [1, 3, self.height, self.width],
            "dtype": self.input.type,
            "labels": self.labels,
            "confidence": confidence,
            "nms_iou": iou,
            "gpu_arena_limit_mb": gpu_memory_mb if provider == "CUDAExecutionProvider" else None,
        }
        self.last_ms = 0.0

    def detect(self, image):
        started = time.perf_counter()
        h, w = image.shape[:2]
        scale = min(self.width / w, self.height / h)
        resized = cv2.resize(image, (round(w * scale), round(h * scale)))
        dw, dh = (self.width - resized.shape[1]) // 2, (self.height - resized.shape[0]) // 2
        canvas = np.full((self.height, self.width, 3), 114, np.uint8)
        canvas[dh : dh + resized.shape[0], dw : dw + resized.shape[1]] = resized
        tensor = np.ascontiguousarray(canvas[:, :, ::-1].transpose(2, 0, 1)[None], dtype=self.dtype) / 255
        rows = np.asarray(self.session.run(None, {self.input.name: tensor})[0])[0]
        # Contract: raw YOLOv8/v11 [1, 4 + num_classes, anchors], no built-in NMS.
        if (
            rows.ndim != 2
            or rows.shape[0] >= rows.shape[1]
            or rows.shape[0] < 5
            or (self.class_count and rows.shape[0] != self.class_count + 4)
        ):
            raise ValueError("Model phải xuất YOLO raw [1, 4+C, N], không kèm NMS")
        rows = rows.T
        ids = rows[:, 4:].argmax(axis=1)
        scores = rows[:, 4:].max(axis=1)
        valid = np.isin(ids, list(self.labels)) & (scores >= self.confidence) & np.isfinite(rows).all(axis=1)
        boxes, confs, classes = [], [], []
        for row, cls, score in zip(rows[valid], ids[valid], scores[valid]):
            x, y, bw, bh = row[:4]
            boxes.append(
                [
                    (float(x - bw / 2) - dw) / scale,
                    (float(y - bh / 2) - dh) / scale,
                    float(bw) / scale,
                    float(bh) / scale,
                ]
            )
            confs.append(float(score))
            classes.append(int(cls))
        results = []
        for cls in set(classes):
            candidates = [i for i, c in enumerate(classes) if c == cls]
            keep = cv2.dnn.NMSBoxes(
                [boxes[i] for i in candidates], [confs[i] for i in candidates], self.confidence, self.iou
            )
            for index in np.asarray(keep).flatten():
                i = candidates[int(index)]
                x, y, bw, bh = boxes[i]
                box = tuple(float(np.clip(v, 0, 1)) for v in (x / w, y / h, (x + bw) / w, (y + bh) / h))
                if box[2] > box[0] and box[3] > box[1]:
                    results.append(Track("", self.labels[cls], box, confs[i]))
        self.last_ms = (time.perf_counter() - started) * 1000
        return results


class OnnxDetectors:
    """One shared session per configured model, batch 1, sequential per frame; no OCR."""

    def __init__(self, config_path, provider):
        path = Path(config_path).resolve()
        config = json.loads(path.read_text(encoding="utf-8"))
        if not 1 <= len(config["models"]) <= 3:
            raise ValueError("Cấu hình cần 1..3 model detector")
        self.models = []
        for item in config["models"]:
            model_path = (path.parent / item["path"]).resolve()
            if item.get("sha256") and file_hash(model_path) != item["sha256"]:
                raise ValueError("Model không khớp SHA256 trong cấu hình")
            model = YoloOnnx(
                model_path,
                provider,
                labels={int(k): v for k, v in item["labels"].items()} if "labels" in item else None,
                class_map=item.get("classes"),
                confidence=item.get("confidence", 0.35),
                size=config.get("input_size", 640),
                gpu_memory_mb=config.get("gpu_memory_mb_per_model", 384),
                threads=config.get("cpu_threads", 2),
                expected_classes=item.get("class_count"),
            )
            # A warmup validates graph execution, dtype and output; it is not an accuracy test.
            model.detect(np.zeros((model.height, model.width, 3), np.uint8))
            self.models.append(model)
        self.last_ms = 0.0
        self.last_models = []
        self.info = {
            "models": [m.info for m in self.models],
            "config_sha256": file_hash(path),
            "relation_method": "person_two_wheeler_geometry_v1",
            "ocr": False,
        }

    @property
    def labels(self):
        return {label for model in self.models for label in model.labels.values()}

    def detect(self, image, needed=None):
        started = time.perf_counter()
        results, self.last_models = [], []
        for model in self.models:
            if needed is None or needed & set(model.labels.values()):
                results.extend(model.detect(image))
                self.last_models.append(model.info["file"])
        self.last_ms = (time.perf_counter() - started) * 1000
        return results


def associate_riders(tracks):
    """Geometric relation candidate, NOT a learned posture class or proof of riding."""
    vehicles = [t for t in tracks if t.label in {"motorcycle", "bicycle"}]
    for person in (t for t in tracks if t.label == "person"):
        person.attributes = {}
        px1, py1, px2, py2 = person.box
        center = (px1 + px2) / 2
        candidates = []
        for vehicle in vehicles:
            vx1, vy1, vx2, vy2 = vehicle.box
            width, height = vx2 - vx1, vy2 - vy1
            overlap = max(0, min(px2, vx2) - max(px1, vx1)) / max(1e-6, min(px2 - px1, width))
            if (
                overlap >= 0.5
                and vx1 <= center <= vx2
                and py1 < vy1 + height * 0.35
                and vy1 - height * 0.25 <= py2 <= vy2 + height * 0.2
            ):
                candidates.append((overlap * min(person.confidence, vehicle.confidence), vehicle))
        if candidates:
            score, vehicle = max(candidates, key=lambda item: item[0])
            person.attributes = {
                "relation": "rider_candidate",
                "vehicle_id": vehicle.id,
                "vehicle_label": vehicle.label,
                "vehicle_box": list(vehicle.box),
                "vehicle_confidence": vehicle.confidence,
                "relation_method": "person_two_wheeler_geometry_v1",
                "relation_score": round(score, 4),
            }
    return tracks


class CentroidTracker:
    """Bounded per-camera baseline tracker; not cross-camera identity."""

    def __init__(self):
        self.tracks = {}
        self.counter = 0
        self.epoch = str(time.time_ns())

    def update(self, detections, timestamp):
        self.tracks = {k: v for k, v in self.tracks.items() if timestamp - v[1] <= 1.5}
        unused = set(self.tracks)
        for detection in sorted(detections, key=lambda t: -t.confidence):
            candidates = [
                (distance(detection.foot, self.tracks[k][0].foot), k)
                for k in unused
                if self.tracks[k][0].label == detection.label
            ]
            best = min(candidates, default=(1, ""))
            if best[0] < 0.12:
                detection.id = best[1]
                unused.remove(best[1])
            else:
                self.counter += 1
                detection.id = self.epoch + "-" + str(self.counter)
            self.tracks[detection.id] = (detection, timestamp)
        return detections


class PlateReader:
    def __init__(self, settings):
        import onnxruntime as ort

        self.detector = YoloOnnx(settings.plate_model, settings.provider, {0: "plate"})
        self.config = json.loads(Path(settings.ocr_config).read_text(encoding="utf-8"))
        self.chars = self.config["characters"]
        if not isinstance(self.chars, list) or not self.chars:
            raise ValueError("OCR characters phải là danh sách theo đúng output model")
        self.blank = int(self.config.get("blank_index", 0))
        self.ocr = ort.InferenceSession(settings.ocr_model, providers=[settings.provider])
        if settings.provider not in self.ocr.get_providers():
            raise ValueError("OCR provider không khả dụng")

    def read(self, image, vehicle):
        h, w = image.shape[:2]
        x1, y1, x2, y2 = [round(v * (w if i % 2 == 0 else h)) for i, v in enumerate(vehicle.box)]
        crop = image[max(0, y1) : min(h, y2), max(0, x1) : min(w, x2)]
        if not crop.size:
            return ""
        plates = self.detector.detect(crop)
        if not plates:
            return ""
        box = max(plates, key=lambda p: p.confidence).box
        ch, cw = crop.shape[:2]
        a, b, c, d = [round(v * (cw if i % 2 == 0 else ch)) for i, v in enumerate(box)]
        plate = crop[b:d, a:c]
        if not plate.size:
            return ""
        width, height = self.config.get("width", 160), self.config.get("height", 48)
        data = cv2.cvtColor(cv2.resize(plate, (width, height)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        data = (data - np.asarray(self.config.get("mean", [0.5] * 3))) / np.asarray(self.config.get("std", [0.5] * 3))
        raw = self.ocr.run(
            None, {self.ocr.get_inputs()[0].name: np.ascontiguousarray(data.transpose(2, 0, 1)[None], dtype=np.float32)}
        )[0]
        if raw.ndim != 3 or raw.shape[0] != 1 or raw.shape[2] != len(self.chars):
            raise ValueError("OCR output phải là [1,T,C] với C khớp characters")
        indices = raw[0].argmax(axis=-1)
        text, last = [], None
        for i in indices:
            if i != self.blank and i != last:
                text.append(self.chars[int(i)])
            last = i
        return "".join(text)
