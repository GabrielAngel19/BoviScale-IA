"""Todas las vistas y todos los pesajes se generan para estas pruebas."""

from io import BytesIO
import json
import unittest

import numpy as np

from equipo.training import FEATURES, MAX, MIN, V1, fit, predict, validate_views


def vector(seed):
    x = np.random.default_rng(seed).random(FEATURES)
    return (x / np.linalg.norm(x)).astype(">f4").tobytes()


def sample(i):
    return dict(animal=f"{i:064x}", date="2026-12-21", kg=220 + i * 27, girth=142 + i * 6,
                v1=vector(i), v2=vector(i + 500) if i % 2 else None)


class TrainingTest(unittest.TestCase):
    def test_wire_format(self):
        view = vector(1)
        validate_views(view)
        validate_views(view, vector(2))
        vector_array = np.frombuffer(view, dtype=">f4")
        for bad in (view[:-1], bytes(len(view)), np.full(FEATURES, np.nan, dtype=">f4").tobytes(),
                    np.ones(FEATURES, dtype=">f4").tobytes(), vector_array.byteswap().tobytes()):
            with self.assertRaises(ValueError):
                validate_views(bad)
        for bad in (view, (-vector_array).astype(">f4").tobytes()):
            with self.assertRaises(ValueError):
                validate_views(view, bad)
        for changes in (dict(kg=float("nan")), dict(kg=0), dict(girth=351)):
            with self.assertRaises(ValueError):
                fit([dict(sample(1), **changes)])

    def test_latest_only_and_repeated_views(self):
        rows = [sample(i) for i in range(MIN - 1)]
        repeated = [
            dict(sample(20), v1=rows[1]["v2"]),
            dict(sample(21), v2=rows[0]["v1"]),
            dict(sample(22), v2=sample(22)["v1"]),
        ]
        older = [dict(sample(i + 11), animal=r["animal"], date="2026-12-20")
                 for i, r in enumerate(rows + repeated)]
        report, model = fit(iter(rows + repeated + older))
        self.assertIsNone(model)
        self.assertIsNone(report["photos"])
        self.assertEqual(report["n"], MIN - 1)
        self.assertEqual(report["duplicate_photos"], 3)
        _, model = fit(rows + [sample(10)] + repeated + older)
        self.assertEqual(model, fit(rows + [sample(10)])[1])
        self.assertEqual(fit([])[0]["n"], 0)

    def test_limit_and_missing_girth(self):
        def many():
            for i in range(MAX):
                yield dict(sample(i), kg=300 + i, girth=160 if i < MIN - 1 else None)
            self.fail("No se deben leer pesajes más antiguos después del límite.")

        report, model = fit(many())
        self.assertEqual(report["n"], MAX)
        self.assertEqual(report["girth_n"], MIN - 1)
        self.assertIsNone(report["tape"])
        self.assertIsNone(report["tape_base"])
        self.assertEqual(predict(model, None, girth=175), round(0.03817763771164048 * 175**1.8, 1))
        with self.assertRaises(ValueError):
            predict(model, None, girth=20)

    def check_metrics(self, result, expected, predicted):
        errors = [abs(y - yhat) for y, yhat in zip(expected, predicted, strict=True)]
        hits = sum(error <= 0.1 * y + 1e-9 for error, y in zip(errors, expected, strict=True))
        self.assertEqual(result["n"], len(expected))
        self.assertEqual(result["hits"], hits)
        self.assertAlmostEqual(result["mae_kg"], sum(errors) / len(errors))
        self.assertAlmostEqual(result["percent"], 100 * hits / len(errors))

    def test_leave_one_animal_out_and_comparable_baselines(self):
        rows = [sample(i) for i in range(10)]
        for i in (1, 4, 8):
            rows[i]["girth"] = None
        report, model = fit(rows)
        self.assertEqual((report, model), fit(rows))
        self.assertNotIn(rows[1]["animal"], json.dumps(report, allow_nan=False))
        with np.load(BytesIO(model), allow_pickle=False) as saved:
            self.assertEqual(saved["support"].shape, (len(rows), FEATURES))
            self.assertEqual(set(saved.files),
                             {"version", "support", "dual", "intercept", "girth_n", "tape_offset"})
        with np.load(V1, allow_pickle=False) as base:
            coeff, bias = base["coefficients"], base["bias"].item()

        photos, tape, photos_base, tape_base = [], [], [], []
        # Reentrena por separado por cada animal para verificar la fórmula rápida.
        for i, row in enumerate(rows):
            _, fold = fit(rows[:i] + rows[i + 1:])
            photos.append(predict(fold, row["v1"], row["v2"]))
            by_view = [np.clip(np.exp(bias + coeff @ np.frombuffer(view, ">f4")), 40, 1300)
                       for view in (row["v1"], row["v2"]) if view]
            photos_base.append(round(float(np.mean(by_view)), 1))
            if row["girth"] is not None:
                tape.append(predict(fold, None, girth=row["girth"]))
                tape_base.append(round(0.03817763771164048 * row["girth"]**1.8, 1))
        kg = [row["kg"] for row in rows]
        kg_measured = [row["kg"] for row in rows if row["girth"] is not None]
        self.check_metrics(report["photos"], kg, photos)
        self.check_metrics(report["photos_base"], kg, photos_base)
        self.check_metrics(report["tape"], kg_measured, tape)
        self.check_metrics(report["tape_base"], kg_measured, tape_base)


if __name__ == "__main__":
    unittest.main()
