"""Verifica las evaluaciones locales de V2–V4 y publica solo métricas agregadas."""
import csv
import json
import math
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
V2, V3, V4 = (ROOT / "data" / f"field-bandas-v{i}" for i in (2, 3, 4))
OUTPUT = ROOT / "docs" / "resultados" / "README.md"
SCENARIOS = {
    "known": "Fuentes conocidas",
    "source_out": "Origen excluido del ajuste",
    "nested": "Origen excluido del ajuste y la selección",
}


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate(result, **calculated):
    for key, value in calculated.items():
        if not math.isclose(result[key], value, abs_tol=1e-8):
            raise ValueError(f"El valor publicado de {key} no coincide con el recálculo.")


def predictions(records, method, expected, metrics):
    """Cruza las dos vistas con la reserva antes de usar sus errores agregados."""
    selected = [r for r in records if r["photos"] == "2" and r.get("version", r.get("mode")) == method]
    if len(selected) != len(expected) or {r["uid"] for r in selected} != expected.keys():
        raise ValueError(f"Casos repetidos, ausentes o fuera de la reserva en {method}.")
    errors = []
    hits = 0
    for row in selected:
        kg = expected[row["uid"]]
        if kg != float(row["weight_kg"]) or not 0 < kg < math.inf:
            raise ValueError("Peso de referencia incoherente.")
        error = abs(float(row["estimated_kg"]) - kg)
        hits += error <= 0.10 * kg + 1e-9
        errors.append(error)
    validate(metrics[method]["2_fotos"]["overall"], n=len(errors), hits=hits,
             within_10_pct=100 * hits / len(errors), mae_kg=mean(errors))
    return selected


def aggregate(records):
    errors = [abs(float(r["estimated_kg"]) - float(r["weight_kg"])) for r in records]
    hits = sum(e <= 0.10 * float(r["weight_kg"]) + 1e-9 for e, r in zip(errors, records))
    return f"{hits}/{len(records)} ({100 * hits / len(records):.2f} %) · {mean(errors):.2f} kg"


def local_results(development, measured):
    ref = rows(V4 / "references.csv")
    if not {r["uid"] for r in ref} <= development:
        raise ValueError("La calibración contiene animales ajenos al desarrollo.")
    trials = rows(V4 / "calibration.csv")
    data = read_json(V4 / "calibration.json")
    table = []
    for size in (5, 10, 20, 30):
        runs = [r for r in trials if int(r["size"]) == size]
        seeds = {r["seed"] for r in runs}
        if len(seeds) != 5 or len(runs) != 2 * len(seeds):
            raise ValueError("Se esperaban dos colecciones en cada una de las cinco repeticiones.")
        rates = []
        for seed in seeds:
            subset = [r for r in runs if r["seed"] == seed]
            ids = {r["uid"] for r in ref if r["seed"] == seed and int(r["size"]) == size}
            if sum(int(r["n"]) for r in subset) != len(measured) or len(ids) != 2 * size:
                raise ValueError("Cambió el tamaño de la reserva o de las referencias locales.")
            rates.append(100 * sum(int(r["hits"]) for r in subset) / len(measured))
        mae = sum(float(r["mae_kg"]) * int(r["n"]) for r in runs) / (len(measured) * len(rates))
        validate(data[str(size)], mean_pct=mean(rates), min_pct=min(rates), max_pct=max(rates), mae_kg=mae)
        table.append(f"| {size} | {mean(rates):.1f} % | {min(rates):.0f}–{max(rates):.0f} % | {mae:.2f} kg |")
    return table


def summary():
    manifest = rows(V2 / "manifest.csv")
    development = {r["uid"] for r in manifest if r["split"] == "development"}
    test = {r["uid"]: float(r["weight_kg"]) for r in manifest if r["split"] == "test"}
    if development & test.keys() or len(manifest) != len(development) + len(test):
        raise ValueError("La partición de desarrollo y prueba es inconsistente.")
    measured = {r["uid"]: test[r["uid"]] for r in rows(V4 / "measurements.csv")
                if r["split"] == "test" and r["girth_cm"]}
    v2 = predictions(rows(V2 / "test_predictions.csv"), "v2", test, read_json(V2 / "test_metrics.json"))
    v3 = read_json(V3 / "test_metrics.json")
    v3["nested"] = read_json(V3 / "nested_metrics.json")
    v4 = read_json(V4 / "test_metrics.json")
    photos, assisted = [], []
    for key, title in SCENARIOS.items():
        previous = rows(V3 / f"{key}_predictions.csv")
        current = rows(V4 / f"{key}_predictions.csv")
        old = predictions(previous, "v2", test, v3[key])
        if key == "known" and aggregate(old) != aggregate(v2):
            raise ValueError("La referencia de V2 difiere de la usada en V3.")
        mid = predictions(previous, "v3", test, v3[key])
        new = predictions(current, "photos", test, v4[key])
        photos.append(f"| {title} | {aggregate(old)} | {aggregate(mid)} | {aggregate(new)} |")
        paired = [r for r in new if r["uid"] in measured]
        tape = predictions(current, "tape_only", measured, v4[key])
        both = predictions(current, "assisted", measured, v4[key])
        assisted.append(f"| {title} | {aggregate(paired)} | {aggregate(tape)} | {aggregate(both)} |")

    return "\n".join([
        "# Evaluación de BoviScale con dos fotografías", "",
        f"Se usaron {len(development)} animales para desarrollo y {len(test)} para prueba. "
        "Un acierto admite una diferencia de hasta ±10 % del peso registrado. "
        "La meta es acertar en al menos el 90 % de los animales.", "",
        "Cada celda muestra aciertos sobre el total, porcentaje de aciertos y error absoluto medio. "
        "La última fila de cada tabla comparativa excluye la colección de destino también de "
        "la selección de parámetros de transferencia. Estas pruebas internas requieren validación en ranchos independientes.", "",
        "## Solo fotos", "", "| Evaluación | V2 | V3 | V4 |", "|---|---:|---:|---:|", *photos, "",
        f"## V4 en los {len(measured)} animales de prueba con perímetro registrado", "",
        "CowDB documenta la medición manual. En CowDatabase2 se interpreta provisionalmente "
        "la columna `Chest heart` como perímetro torácico en centímetros.", "",
        "| Evaluación | Solo fotos | Solo perímetro | Fotos y perímetro |", "|---|---:|---:|---:|", *assisted, "",
        "## V4 con calibración local, fotos y perímetro", "",
        "Cada repetición parte de la exclusión del origen durante el ajuste y la selección. "
        "Se tomaron las referencias locales del desarrollo y se evaluó la misma reserva con perímetro "
        "en cinco repeticiones.", "",
        "| Referencias por origen | Acierto medio | Rango observado | Error absoluto medio |",
        "|---:|---:|---:|---:|", *local_results(development, measured), "",
        "## Reproducción", "",
        "Tras ejecutar las evaluaciones de [V2](../field-bandas-v2.md), [V3](../field-bandas-v3.md) "
        "y [V4](../field-bandas-v4.md), ejecute `python scripts/export_results.py` desde la raíz del proyecto. "
        "El script verifica las tablas locales y regenera este resumen sin publicar los registros individuales.", "",
    ])


if __name__ == "__main__":
    content = summary()
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    OUTPUT.write_text(content, encoding="utf-8")
