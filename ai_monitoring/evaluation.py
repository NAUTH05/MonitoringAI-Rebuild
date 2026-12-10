"""Class-aware greedy matching at a fixed IoU; this is not COCO mAP."""

import math
from collections import defaultdict


def iou(a, b):
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area_a, area_b = (a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])
    return intersection / max(1e-9, area_a + area_b - intersection)


def evaluate(predictions, annotations, threshold=0.5):
    predicted = {row["image"]: row for row in predictions}
    actual = {row["image"]: row for row in annotations}
    if len(actual) != len(annotations) or len(predicted) != len(predictions) or set(predicted) != set(actual):
        raise ValueError("Ground truth phải có đúng một bản ghi cho mỗi ảnh dự đoán, kể cả ảnh không có đối tượng")
    counts = defaultdict(lambda: dict(tp=0, fp=0, fn=0))
    for name, row in predicted.items():
        truth = actual[name]["objects"]
        for obj in truth + row["detections"]:
            box = obj["box"]
            if (
                not obj["label"]
                or len(box) != 4
                or any(not math.isfinite(x) or not 0 <= x <= 1 for x in box)
                or box[2] <= box[0]
                or box[3] <= box[1]
            ):
                raise ValueError("Nhãn và box chuẩn hoá [x1,y1,x2,y2] không hợp lệ")
        matched = set()
        for detection in sorted(row["detections"], key=lambda obj: -obj["confidence"]):
            candidates = [
                (iou(detection["box"], target["box"]), i)
                for i, target in enumerate(truth)
                if i not in matched and target["label"] == detection["label"]
            ]
            score, index = max(candidates, default=(0, -1))
            if score >= threshold:
                matched.add(index)
                counts[detection["label"]]["tp"] += 1
            else:
                counts[detection["label"]]["fp"] += 1
        for i, target in enumerate(truth):
            if i not in matched:
                counts[target["label"]]["fn"] += 1

    def metrics(item):
        tp, fp, fn = item["tp"], item["fp"], item["fn"]
        return {
            **item,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        }

    return {
        "images": len(predictions),
        "iou_threshold": threshold,
        "method": "greedy_class_aware_fixed_threshold",
        "by_class": {label: metrics(values) for label, values in sorted(counts.items())},
        "micro": metrics({key: sum(values[key] for values in counts.values()) for key in ("tp", "fp", "fn")}),
        "note": "Precision/recall/F1 ở ngưỡng confidence của lần dự đoán; không phải COCO mAP hoặc accuracy phân loại tư thế.",
    }
