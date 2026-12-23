"""Restauración manual de los pesos de escritorio con Python 3.9 o posterior."""
import argparse
import os
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile


PARTS = Path(__file__).resolve().parent
MODEL = PARTS.parent
CHUNK = 16_000_000
# Las rutas de salida se fijan aquí, nunca se toman del manifiesto.
ARCHIVES = (
    (
        "dino.onnx", 88_459_888,
        "83141175ec78b4ff9a2bb58a4c7c264ba0054d1c2e122e5a8114b79a8d4179ea",
        ("field-bandas-v3/dino.onnx", "field-bandas-v4/dino.onnx"),
    ),
    (
        "v4-regressor.npz", 95_112_699,
        "d6a4a5e3078e953552be93cf8e06ac4c3a41aead3eb6fd60e31235fe7944a17d",
        ("field-bandas-v4/regressor.npz",),
    ),
)


def verify_file(path, size, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
        raise ValueError(f"No es un archivo regular del tamaño esperado: {path}")
    digest = sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise ValueError(f"SHA-256 diferente en {path}. Se conserva el archivo existente.")


def join_parts(stem, size, expected, checksums, output=None):
    digest = sha256()
    for index, offset in enumerate(range(0, size, CHUNK), 1):
        name = f"{stem}.part-{index:03d}"
        path = PARTS / name
        length = min(CHUNK, size - offset)
        if path.is_symlink() or not path.is_file() or path.stat().st_size != length:
            raise ValueError(f"Falta un fragmento o su tamaño es incorrecto: {name}")
        data = path.read_bytes()
        if len(data) != length or sha256(data).hexdigest() != checksums.get(name):
            raise ValueError(f"SHA-256 incorrecto en {name}. Vuelve a descargar el fragmento.")
        digest.update(data)
        if output is not None:
            output.write(data)
    if digest.hexdigest() != expected:
        raise ValueError(f"El contenido reconstruido de {stem} no coincide con el original.")


def restore(verify_only):
    checksums = {}
    for line in (PARTS / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        if name in checksums:
            raise ValueError(f"Fragmento duplicado en el manifiesto: {name}")
        checksums[name] = digest

    missing = []
    for stem, size, expected, paths in ARCHIVES:
        join_parts(stem, size, expected, checksums)
        for name in paths:
            path = MODEL / name
            if path.parent.is_symlink() or path.is_symlink():
                raise ValueError(f"No se admiten enlaces simbólicos en el destino: {name}")
            if path.exists() or verify_only:
                verify_file(path, size, expected)
                print(f"Verificado · {name}")
            else:
                missing.append((path, stem, size, expected))

    for path, stem, size, expected in missing:
        path.parent.mkdir(exist_ok=True)
        tmp = NamedTemporaryFile(dir=path.parent, prefix=".boviscale-", delete=False)
        temp_path = Path(tmp.name)
        try:
            with tmp:
                join_parts(stem, size, expected, checksums, tmp)
            verify_file(temp_path, size, expected)
            # Publicar solo archivos completos, sin sustituir un destino creado entretanto.
            os.link(temp_path, path)
            print(f"Restaurado · {path.relative_to(MODEL)}")
        finally:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verificar", action="store_true",
                        help="Comprueba los fragmentos y los pesos sin crear archivos.")
    try:
        restore(parser.parse_args().verificar)
    except (OSError, ValueError) as exc:
        sys.exit(f"No se completó la verificación. {exc}")
