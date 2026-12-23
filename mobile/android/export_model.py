"""Empaqueta el encoder y los coeficientes originales de V1 sin instalar NumPy."""
import argparse
from ast import literal_eval
from math import isfinite
from pathlib import Path
import shutil
import struct
from zipfile import ZipFile


MODEL = Path(__file__).resolve().parents[2] / "model"


def doubles(archive, name, shape=()):
    """El regresor de V1 contiene exclusivamente arrays .npy 1.0 float64."""
    raw = archive.read(name + ".npy")
    if raw[:8] != b"\x93NUMPY\x01\x00":
        raise ValueError(f"Formato no admitido para {name}.")
    end = 10 + int.from_bytes(raw[8:10], "little")
    header = literal_eval(raw[10:end].decode("ascii").strip())
    if header != dict(descr="<f8", fortran_order=False, shape=shape):
        raise ValueError(f"Forma o tipo inesperado para {name}.")
    values = struct.unpack(f"<{shape[0] if shape else 1}d", raw[end:])
    if not all(map(isfinite, values)):
        raise ValueError(f"Valores no finitos en {name}.")
    return values


def export(assets):
    with ZipFile(MODEL / "regressor.npz") as archive:
        values = doubles(archive, "coefficients", (1280,))
        for key in ("bias", "min_weight_kg", "max_weight_kg"):
            values += doubles(archive, key)
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "regressor.bin").write_bytes(struct.pack(">4s1283d", b"BOV1", *values))
    shutil.copyfile(MODEL / "encoder.onnx", assets / "encoder.onnx")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    export(parser.parse_args().assets)
