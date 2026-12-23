"""Extrae descriptores DINOv2 de las fotos ya preparadas para V2."""
from hashlib import sha256
from pathlib import Path

import numpy as np

from prepare_v2 import BASE
from train_v2 import read_data
from vision import Encoder, dino_features, input_tensor

V3 = Path("data/field-bandas-v3")
DINO_SHA = "83141175ec78b4ff9a2bb58a4c7c264ba0054d1c2e122e5a8114b79a8d4179ea"


def encode():
    rows, _ = read_data(BASE)
    model = V3 / "dino.onnx"
    if sha256(model.read_bytes()).hexdigest() != DINO_SHA:
        raise ValueError("Compruebe el archivo DINOv2-small.")
    encoder = Encoder(model)
    pixels = np.load(BASE / "rgb.npy", mmap_mode="r")
    if pixels.shape != (len(rows), 2, 224, 224, 3):
        raise ValueError("Cantidad o tamaño de fotografías inesperado.")
    vectors = []
    for i, rgb in enumerate(pixels.reshape(-1, 224, 224, 3)):
        output, = encoder.session.run(None, {encoder.input_name: input_tensor(rgb)})
        vectors.append(dino_features(output))
        if (i + 1) % 100 == 0:
            print(i+1, "/", len(rows)*2, flush=True)
    np.savez(V3 / "features.npz", **{k: np.stack([item[k] for item in vectors]) for k in vectors[0]},
             manifest=sha256((BASE / "manifest.csv").read_bytes()).hexdigest(),
             encoder=DINO_SHA, mobile=sha256((BASE / "features.onnx").read_bytes()).hexdigest())


if __name__ == "__main__":
    encode()
