"""Calcula representaciones visuales congeladas, sin usar el peso ni el origen."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

import numpy as np
import onnx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vision import Encoder, input_tensor, v2_features


def export_features(path, dest):
    model = onnx.load(path)
    # Nombres de las dos capas residuales del MobileNetV2-12 de V1.
    for name, channels, size in (("426", 96, 14), ("452", 160, 7)):
        model.graph.output.append(
            onnx.helper.make_tensor_value_info(name, onnx.TensorProto.FLOAT, [None, channels, size, size])
        )
    onnx.checker.check_model(model)
    onnx.save(model, dest)


def encode(path):
    dest = path / "features.onnx"
    export_features(path / "mask_encoder.onnx", dest)
    encoder = Encoder(dest)
    pixels = np.load(path / "rgb.npy", mmap_mode="r")
    all_features = []
    original = []
    for i, pair in enumerate(pixels):
        for rgb in pair:
            tensor = input_tensor(rgb)
            outputs = encoder.session.run(None, {encoder.input_name: np.concatenate([tensor, tensor[..., ::-1]])})
            pooled = outputs[0][0].reshape(-1)
            original.append(pooled / np.linalg.norm(pooled))
            all_features.append(v2_features(outputs))
        if (i + 1) % 100 == 0:
            print(i+1, "/", len(pixels), flush=True)
    np.savez(path / "features.npz", **{key: np.stack([item[key] for item in all_features])
                                      for key in all_features[0]}, v1=np.stack(original),
             manifest=sha256((path / "manifest.csv").read_bytes()).hexdigest(),
             encoder=sha256(dest.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/field-bandas-v2"))
    encode(parser.parse_args().data)
