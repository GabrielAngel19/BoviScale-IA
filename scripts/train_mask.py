"""Train a foreground classifier on frozen MobileNetV2 feature maps."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vision import IMAGE_SIZE, input_tensor, pad_rgb

# Intermediate outputs of the specific MobileNetV2-12 encoder bundled with V1.
BASE_SHA = "faa6d50c5de9580630cefca22dbe1d2b2cf0f7ec79f819be351f1184e4886cb1"
LAYERS = [("339", 56, 24), ("365", 28, 32), ("400", 14, 64),
          ("426", 14, 96), ("452", 7, 160), ("624", 7, 320)]
CHANNELS = sum(channels for _, _, channels in LAYERS)
SIDE = 28
SAMPLES = 64
SEED = 20261221
EPOCHS = 12


def constant(graph, name, values):
    graph.initializer.append(numpy_helper.from_array(np.array(values, dtype=np.float32), name))
    return name


def features_model():
    encoded = (ROOT / "model/encoder.onnx").read_bytes()
    if sha256(encoded).hexdigest() != BASE_SHA:
        raise ValueError("The input encoder is incompatible with the requested layers.")
    model = onnx.load_model_from_string(encoded)
    graph = model.graph
    roi = constant(graph, "mask_roi", [])
    maps = []
    for layer, size, _ in LAYERS:
        if size == SIDE:
            maps.append(layer)
            continue
        scale = constant(graph, f"scale_{layer}", [1, 1, SIDE / size, SIDE / size])
        maps.append(f"resized_{layer}")
        graph.node.append(helper.make_node("Resize", [layer, roi, scale], [maps[-1]], mode="linear"))
    graph.node.append(helper.make_node("Concat", maps, ["mask_features"], axis=1))
    return model


def output(graph, name, channels):
    graph.output.append(helper.make_tensor_value_info(name, TensorProto.FLOAT, ["batch_size", channels, SIDE, SIDE]))


def session(model):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    return ort.InferenceSession(model.SerializeToString(), options, providers=["CPUExecutionProvider"])


def polygon_mask(label, classes):
    mask = Image.new("L", (448, 448))
    draw = ImageDraw.Draw(mask)
    if not label.strip():
        raise ValueError("Empty annotation")
    for line in label.strip().splitlines():
        category, *points = map(float, line.split())
        if (category not in range(classes) or len(points) < 6 or len(points) % 2
                or not all(0 <= value <= 1 for value in points)):
            raise ValueError("Invalid polygon")
        draw.polygon([value * 447 for value in points], fill=255)
    return mask


def labeled_images(archive, source, counts):
    paths = sorted(name for name in archive.namelist() if "/images/" in name and not name.endswith("/"))
    groups = defaultdict(set)
    if source == "Cow Weight Detect":
        for name in paths:
            groups[Path(name).name.split("_")[0]].add(name.split("/")[0])
    for name in paths:
        if source == "Cow Weight Detect":
            group = groups[Path(name).name.split("_")[0]]
            split = name.split("/")[0]
            if "test" in group or (split == "train" and "valid" in group):
                counts["excluded_split_overlap_or_test"] += 1
                continue
            label = name.replace("/images/", "/labels/")
            classes = 5
        else:
            split = Path(name).parent.name
            label = name.replace("/images/", "/lables/")
            classes = 1
        annotations = archive.read(str(Path(label).with_suffix(".txt"))).decode("utf-8-sig")
        try:
            mask = polygon_mask(annotations, classes)
        except ValueError:
            counts["invalid_or_empty"] += 1
            continue
        # The class bins of Cow Weight Detect are unreliable. Only the union of
        # foreground polygons is used here. No kilogram values enter this model.
        subset = "train" if split == "train" else "validation"
        counts[subset] += 1
        yield subset, name, mask


def prepare(raw, mask):
    with Image.open(BytesIO(raw)) as photo:
        orientation = photo.getexif().get(274, 1)
        image = ImageOps.exif_transpose(photo).convert("RGB")
    if orientation == 8:
        mask = mask.transpose(Image.Transpose.ROTATE_90)
    elif orientation not in (0, 1):
        raise ValueError("Unsupported EXIF orientation in mask dataset.")
    pixels = input_tensor(pad_rgb(image))
    # Match the padded image region, retaining soft coverage at the boundary.
    scale = IMAGE_SIZE / max(image.size)
    shape = tuple(max(1, round(length * scale)) for length in image.size)
    canvas = Image.new("L", (IMAGE_SIZE, IMAGE_SIZE))
    canvas.paste(mask.resize(shape, Image.Resampling.BILINEAR),
                 tuple(round((IMAGE_SIZE - length) / 2) for length in shape))
    target = np.asarray(canvas.resize((SIDE, SIDE), Image.Resampling.BOX), dtype=np.float32) / 255
    return pixels, target


def collect(cache, rng):
    model = features_model()
    output(model.graph, "mask_features", CHANNELS)
    extractor = session(model)
    counts = defaultdict(Counter)
    validation = defaultdict(list)
    seen = {}
    # Preallocate one matrix to avoid retaining a separate copy of every map.
    samples = np.empty((1269 * SAMPLES, CHANNELS), np.float32)
    targets = np.empty(len(samples), np.float32)
    used = 0
    for pattern, source in (("*archive1.zip", "Cow Segmentation"), ("*Cow Weight Detect*.zip", "Cow Weight Detect")):
        path, = cache.glob(pattern)
        with ZipFile(path) as archive:
            for subset, name, mask in labeled_images(archive, source, counts[source]):
                raw = archive.read(name)
                digest = sha256(raw).hexdigest()
                if digest in seen:
                    raise ValueError(f"Duplicate mask image {name} vs {seen[digest]}")
                seen[digest] = name
                pixels, target = prepare(raw, mask)
                if subset == "validation":
                    validation[source].append((pixels, target >= 0.5))
                    continue
                maps, = extractor.run(["mask_features"], {"input": pixels})
                indices = rng.choice(SIDE * SIDE, SAMPLES, replace=False)
                samples[used:used+SAMPLES] = maps[0].reshape(CHANNELS, -1).T[indices]
                targets[used:used+SAMPLES] = target.ravel()[indices]
                used += SAMPLES
        print(source, counts[source], flush=True)
    return samples[:used], targets[:used, None], validation, counts


def fit(x, y, rng):
    # BCE on uniformly sampled feature pixels, one 64-unit ReLU layer, Adam.
    center = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), 1e-4)
    x -= center
    x /= scale
    w = rng.standard_normal((CHANNELS, 64), dtype=np.float32) * np.float32((2 / CHANNELS)**0.5)
    b = np.zeros(64, np.float32)
    v = rng.standard_normal((64, 1), dtype=np.float32) * 0.05
    c = np.zeros(1, np.float32)
    params = (w, b, v, c)
    m = [np.zeros_like(p) for p in params]
    s = [np.zeros_like(p) for p in params]
    step = 0
    for epoch in range(EPOCHS):
        order = rng.permutation(len(y))
        lr = 0.0015 if epoch < 8 else 0.0005
        for start in range(0, len(y), 512):
            batch = order[start:start+512]
            features = x[batch]
            hidden = np.maximum(features @ w + b, 0)
            logits = hidden @ v + c
            prob = 1 / (1 + np.exp(-logits.clip(-40, 40)))
            delta = (prob - y[batch]) / len(batch)
            dh = (delta @ v.T) * (hidden > 0)
            grads = (features.T @ dh, dh.sum(axis=0), hidden.T @ delta, delta.sum(axis=0))
            step += 1
            for param, grad, mean, variance in zip(params, grads, m, s):
                mean *= 0.9
                mean += 0.1 * grad
                variance *= 0.999
                variance += 0.001 * grad**2
                param -= lr * (mean / (1 - 0.9**step)) / (np.sqrt(variance / (1 - 0.999**step)) + 1e-8)
    w /= scale[:, None]
    b -= center @ w
    return [(w, b), (v, c)]


def export(params):
    model = features_model()
    graph = model.graph
    previous = "mask_features"
    for index, (weight, bias) in enumerate(params):
        w = constant(graph, f"mask_w{index}", weight.T[:, :, None, None])
        b = constant(graph, f"mask_b{index}", bias)
        result = f"mask_conv{index}"
        graph.node.append(helper.make_node("Conv", [previous, w, b], [result], kernel_shape=[1, 1]))
        previous = "mask_hidden" if index == 0 else "mask_probability"
        graph.node.append(helper.make_node("Relu" if index == 0 else "Sigmoid", [result], [previous]))
    output(graph, "mask_probability", 1)
    onnx.checker.check_model(model)
    return model


def validate(model, validation):
    original = session(onnx.load(ROOT / "model/encoder.onnx"))
    encoder = session(model)
    metrics = {}
    for source, images in validation.items():
        iou, dice = [], []
        for index, (pixels, target) in enumerate(images):
            features, prob = encoder.run(None, {"input": pixels})
            if index == 0:
                np.testing.assert_allclose(features, original.run(None, {"input": pixels})[0], atol=1e-5)
            predicted = prob[0, 0] >= 0.5
            intersection = np.count_nonzero(predicted & target)
            iou.append(intersection / np.count_nonzero(predicted | target))
            dice.append(2 * intersection / (predicted.sum() + target.sum()))
        metrics[source] = {"images": len(images), "mean_iou": float(np.mean(iou)), "mean_dice": float(np.mean(dice))}
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / "data/audit/cache")
    parser.add_argument("--output", type=Path, default=ROOT / "data/field-bandas-v2")
    args = parser.parse_args()
    rng = np.random.default_rng(SEED)
    x, y, validation, counts = collect(args.cache, rng)
    model = export(fit(x, y, rng))
    metrics = {"seed": SEED, "base_sha256": BASE_SHA, "epochs": EPOCHS, "pixels_per_image": SAMPLES,
               "training_pixels": len(y), "side": SIDE, "threshold": 0.5,
               "counts": counts, "validation": validate(model, validation)}
    print(json.dumps(metrics, indent=2))
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "mask_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    onnx.save(model, args.output / "mask_encoder.onnx")


if __name__ == "__main__":
    main()
