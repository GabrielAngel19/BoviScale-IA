"""Extrae del primer plano los descriptores visuales para los experimentos de V4."""
import numpy as np
from PIL import Image

from train_v3 import BASE, DINO_SHA, V3, digest
from prepare_v2 import save_csv
from prepare_v4 import V4
from train_v2 import aggregate, prediction, read_data
from train_v4 import labels, robust_transfer
from vision import DINO_FILENAME, Encoder, dino_features, input_tensor, pad_rgb


def body_crop(padded, mask):
    """Centra la silueta sin estirarla y atenúa las regiones ajenas al animal."""
    values = mask.reshape(28, 28)
    values = values / max(float(values.max()), 1e-8)
    ys, xs = np.where(values > .4)
    if len(xs) < 20:
        return padded
    # Dejar dos celdas de margen para no recortar patas ni lomo.
    left, top = max(0, xs.min()-2), max(0, ys.min()-2)
    right, bottom = min(28, xs.max()+3), min(28, ys.max()+3)
    alpha = np.clip((values - .05) / .65, 0., 1.)
    blend = Image.fromarray((255 * alpha).astype(np.uint8)).resize(padded.size, Image.Resampling.BILINEAR)
    neutral = Image.new("RGB", padded.size, (124, 116, 104))
    image = Image.composite(padded, neutral, blend)
    return pad_rgb(image.crop(tuple(int(x * 8) for x in (left, top, right, bottom))))


def compare_crops():
    """Ablación opcional. No modifica el modelo publicado."""
    rows, blocks = read_data(BASE)
    dev = np.array([r["split"] == "development" for r in rows])
    y, bands, source = labels([r for r in rows if r["split"] == "development"])
    body = blocks["body"][dev.repeat(2)].astype(float)
    with np.load(V3 / "features.npz") as full, np.load(V4 / "body.npz") as crops:
        if full["manifest"].item() != crops["manifest"].item() or digest(BASE / "manifest.csv") != crops["manifest"].item():
            raise ValueError("Fotos de particiones distintas.")
        cls = full["cls"][dev.repeat(2)].astype(float)
        crop = crops["cls"][dev.repeat(2)].astype(float)
    records = []
    for name, matrix in (("original", np.c_[cls, .5*body]), ("with_crop", np.c_[cls, .5*body, .5*crop])):
        x = matrix / np.linalg.norm(matrix, axis=1, keepdims=True)
        pred = np.empty(len(x))
        for held in np.unique(source):
            train = source != held
            idx = train.repeat(2)
            beta, bias = robust_transfer(x[idx], y[train], bands[train], 4/idx.sum())
            pred[~idx] = prediction(x[~idx] @ beta + bias)
        error = abs(aggregate(pred, 2) - y)
        records.append(dict(variant=name, hits=int((error <= y*.1+1e-9).sum()), n=len(y), mae_kg=error.mean()))
    save_csv(V4 / "crop_comparison.csv", records)
    print(records)


def main():
    V4.mkdir(exist_ok=True, parents=True)
    path = V3 / DINO_FILENAME
    if digest(path) != DINO_SHA:
        raise ValueError("DINOv2 no coincide con el modelo de referencia.")
    rows, blocks = read_data(BASE)
    masks = blocks["mask"]
    del blocks
    frames = np.load(BASE / "rgb.npy", mmap_mode="r").reshape(-1, 224, 224, 3)
    if len(frames) != 2 * len(rows):
        raise ValueError("Conjunto RGB incompleto.")
    dino = Encoder(path)
    result = []
    for i, (rgb, mask) in enumerate(zip(frames, masks, strict=True)):
        tensor = input_tensor(body_crop(Image.fromarray(rgb), mask))
        raw, = dino.session.run(None, {dino.input_name: tensor})
        result.append(dino_features(raw))
        if (i + 1) % 200 == 0:
            print(i+1, "/", len(frames), flush=True)
    np.savez(V4 / "body.npz", **{key: np.stack([r[key] for r in result]) for key in result[0]},
             manifest=digest(BASE / "manifest.csv"), mobile=digest(BASE / "features.onnx"), dino=DINO_SHA)


if __name__ == "__main__":
    main()
    compare_crops()
