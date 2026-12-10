"""Inspect ONNX graph metadata without executing pickle/PT files."""

import argparse
import json
from collections import Counter
from pathlib import Path

import onnx


def inspect(path):
    model = onnx.load(str(path), load_external_data=False)

    def tensors(values):
        return [
            {
                "name": value.name,
                "dtype": onnx.TensorProto.DataType.Name(value.type.tensor_type.elem_type),
                "shape": [d.dim_value or d.dim_param for d in value.type.tensor_type.shape.dim],
            }
            for value in values
        ]

    return {
        "file": str(path),
        "bytes": path.stat().st_size,
        "ir": model.ir_version,
        "opset": [{"domain": o.domain, "version": o.version} for o in model.opset_import],
        "inputs": tensors(model.graph.input),
        "outputs": tensors(model.graph.output),
        "metadata": {p.key: p.value for p in model.metadata_props},
        "initializer_types": dict(
            Counter(onnx.TensorProto.DataType.Name(v.data_type) for v in model.graph.initializer)
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps([inspect(path) for path in args.paths], ensure_ascii=True, indent=2))
