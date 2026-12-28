"""Construye la PWA autocontenida con el modelo distribuido en Android."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from mobile.android.export_model import export


HERE = Path(__file__).resolve().parent
ORT_URL = "https://registry.npmjs.org/onnxruntime-web/-/onnxruntime-web-1.22.0.tgz"
ORT_SHA512 = "Ud/+EBo6mhuaQWt/OjaOk0iNWjXqJoeeMFr6xQEERZdIZH2OWpGzuujz7lfuOBjUa6TEE/sc4nb7Da5dNL34fg=="
RUNTIME = (
    "ort.wasm.min.mjs",
    "ort-wasm-simd-threaded.mjs",
    "ort-wasm-simd-threaded.wasm",
)


def build(output, archive):
    # Construir en un directorio nuevo evita incluir archivos de builds anteriores.
    with TemporaryDirectory() as work:
        public = Path(work) / "public"
        shutil.copytree(HERE / "campo", public)
        if archive is None:
            archive = Path(work) / "runtime.tgz"
            with urlopen(ORT_URL, timeout=90) as response, archive.open("wb") as dest:
                shutil.copyfileobj(response, dest)
        with archive.open("rb") as source:
            actual = hashlib.file_digest(source, "sha512").digest()
        if actual != base64.b64decode(ORT_SHA512):
            raise ValueError(
                "La descarga de ONNX Runtime Web está incompleta o cambió."
            )
        engine = public / "motor"
        export(engine)
        with tarfile.open(archive, "r:gz") as package:
            for name in RUNTIME:
                with (
                    package.extractfile("package/dist/" + name) as src,
                    (engine / name).open("wb") as dst,
                ):
                    shutil.copyfileobj(src, dst)
        for notice in (HERE.parent / "mobile/android/notices").glob("ONNXRuntime*.txt"):
            shutil.copyfile(notice, engine / notice.name)
        files = sorted(item for item in public.rglob("*") if item.is_file())
        signature = hashlib.sha256()
        for item in files:
            signature.update(item.relative_to(public).as_posix().encode() + b"\0")
            with item.open("rb") as source:
                signature.update(hashlib.file_digest(source, "sha256").digest())
        assets = [p.relative_to(public).as_posix() for p in files if p.name != "sw.js"]
        worker = public / "sw.js"
        worker.write_text(
            worker.read_text()
            .replace("__CAMPO_BUILD__", signature.hexdigest()[:16])
            .replace("/* CAMPO_ASSETS */ []", json.dumps(assets))
        )
        shutil.copytree(public, output, dirs_exist_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime", type=Path, help="Paquete npm oficial ya descargado"
    )
    parser.add_argument("--output", type=Path, default=HERE / "campo_dist")
    args = parser.parse_args()
    build(args.output, args.runtime)
