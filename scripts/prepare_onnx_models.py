"""Repair ambiguous intermediate shape annotations and fix the verified batch-1 input profile."""

import argparse
import json
import sys
from pathlib import Path

import onnx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_monitoring.inference import file_hash


def prepare(config_path, size):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    for item in config["models"]:
        original = config_path.parent / item.get("original_path", item["path"])
        expected = item.get("original_sha256", item["sha256"])
        if file_hash(original) != expected:
            raise ValueError("Original model hash differs from manifest")
        model = onnx.load(str(original))
        if len(model.graph.input) != 1 or len(model.graph.output) != 1:
            raise ValueError("Expected one input and one output")
        nodes = [node.SerializeToString() for node in model.graph.node]
        weights = [value.SerializeToString() for value in model.graph.initializer]
        # The reference exports reuse literal 'unk' for distinct internal dimensions (2,4,64...).
        # ValueInfo is optional metadata: let ORT infer internal shapes from the unchanged graph.
        del model.graph.value_info[:]
        dims = model.graph.input[0].type.tensor_type.shape.dim
        for dim, value in zip(dims, [1, 3, size, size]):
            dim.Clear()
            dim.dim_value = value
        output_dims = model.graph.output[0].type.tensor_type.shape.dim
        for dim, value in zip(output_dims, [1, 4 + item["class_count"], sum((size // s) ** 2 for s in (8, 16, 32))]):
            dim.Clear()
            dim.dim_value = value
        onnx.checker.check_model(model)
        assert nodes == [node.SerializeToString() for node in model.graph.node]
        assert weights == [value.SerializeToString() for value in model.graph.initializer]
        target = original.with_name(original.stem + f".b1-{size}.onnx")
        onnx.save(model, str(target))
        item.update(
            original_path=original.name,
            original_sha256=expected,
            path=target.name,
            sha256=file_hash(target),
            preparation={
                "method": "clear_intermediate_value_info_and_fix_io_profile_v1",
                "input": [1, 3, size, size],
                "nodes_unchanged": True,
                "initializers_unchanged": True,
            },
        )
    config["input_size"] = size
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Prepared model config: " + str(config_path.resolve()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("models/detector.json"))
    parser.add_argument("--size", type=int, choices=[320, 416, 512, 640], default=640)
    args = parser.parse_args()
    prepare(args.config, args.size)
