"""Prueba de campo reproducible contra un servidor local y una base temporal."""

import argparse
import csv
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4

import numpy as np
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server, WSGIRequestHandler

from .service import create_app
from .test_service import event
from weight_lab import load_regressor, predict_weight_kg
from vision import Encoder


class Quiet(WSGIRequestHandler):
    def log_request(self, *args):
        pass


def serve(app, port=0):
    server = make_server("127.0.0.1", port, app, threaded=True, request_handler=Quiet)
    Thread(target=server.serve_forever, daemon=True).start()
    return server


def run(engine):
    with TemporaryDirectory() as temp, sync_playwright() as playwright:
        admin_key = secrets.token_urlsafe(32)
        admin = {"Authorization": "Bearer " + admin_key}
        app = create_app(
            Path(temp) / "campo.sqlite", sha256(admin_key.encode()).hexdigest()
        )
        client = app.test_client()
        group = client.post(
            "/api/admin/teams", headers=admin, json={"name": "Rancho de prueba"}
        ).json["group_id"]

        def invite(name, download):
            return client.post(
                "/api/admin/devices",
                headers=admin,
                json={"group_id": group, "name": name, "can_download": download},
            ).json["code"]

        previous = {
            "Authorization": "Bearer " + invite("Báscula", False),
            "X-Campo-Install": str(uuid4()),
        }
        client.post("/api/link", headers=previous, json={})
        assert (
            client.post(
                "/api/events",
                headers=previous,
                json=dict(event(1), tag="Solo para el panel"),
            ).status_code
            == 200
        )
        code = invite("Prueba web", True)
        image = Image.fromarray(
            np.random.default_rng(44).integers(0, 256, (231, 349, 3), dtype=np.uint8)
        )
        blob = BytesIO()
        image.save(blob, format="PNG")
        model = Path(__file__).resolve().parents[1] / "model"
        reference = predict_weight_kg(
            Encoder(model / "encoder.onnx"), load_regressor(model), image
        )
        server = serve(app)
        port = server.server_port
        url = f"http://127.0.0.1:{port}/campo/"
        browser = getattr(playwright, engine).launch()
        context = browser.new_context(
            **playwright.devices["iPhone 13"], locale="es-MX", accept_downloads=True
        )
        errors = []

        def tab():
            p = context.new_page()
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.on(
                "console",
                lambda m: (
                    print("Navegador:", m.text[:240], flush=True)
                    if m.type == "error"
                    else None
                ),
            )
            p.set_default_timeout(20000)
            return p

        try:
            page = tab()
            page.goto(url)
            expect(page.locator("#ready")).to_contain_text(
                "Lista sin conexión", timeout=60000
            )
            page.fill("#code", code)
            page.get_by_role("button", name="Vincular este dispositivo").click()
            expect(page.locator("#banner")).to_contain_text("datos descargados")
            page.get_by_role("button", name="Historial", exact=True).click()
            expect(page.locator("#history li")).to_have_count(1)
            assert "Solo para el panel" not in page.locator("#history").inner_text()
            context.set_offline(True)
            server.shutdown()
            server.server_close()
            page.close()
            page = tab()
            page.goto(url)
            page.get_by_role("button", name="Historial", exact=True).click()
            expect(page.locator("#history li")).to_have_count(1)
            page.get_by_role("button", name="Capturar", exact=True).click()
            page.fill("#tag", "WEB-042")
            page.fill("#kg", "410.5")
            page.check("#share-tag")
            page.set_input_files(
                "#photo1",
                {
                    "name": "prueba.png",
                    "mimeType": "image/png",
                    "buffer": blob.getvalue(),
                },
            )
            page.click("#save")
            try:
                expect(page.locator("#result")).to_be_visible(timeout=60000)
            except AssertionError:
                print(
                    "Estado de captura:",
                    page.locator("#banner").inner_text(),
                    flush=True,
                )
                raise
            prediction = float(
                page.locator("#result strong")
                .inner_text()
                .replace("kg", "")
                .strip()
                .replace(",", ".")
            )
            assert abs(prediction - reference) < 0.16, (prediction, reference)
            page.get_by_role("button", name="Historial", exact=True).click()
            expect(page.locator("#history")).to_contain_text("Pendiente")
            page.get_by_role("button", name="Ver fotos").click()
            expect(page.locator("#picture-list img")).to_be_visible()
            page.click("#close-pictures")
            assert (
                client.get(
                    "/api/admin/teams/" + group + "/estimates", headers=admin
                ).json["estimates"]
                == []
            )
            page.close()
            page = tab()
            page.goto(url)
            page.get_by_role("button", name="Historial", exact=True).click()
            expect(page.locator("#history")).to_contain_text("Pendiente")
            server = serve(app, port)
            panel = browser.new_page()
            panel.goto(url.removesuffix("campo/"))
            panel.fill("#key", admin_key)
            panel.get_by_role("button", name="Entrar al panel").click()
            expect(panel.locator("#weight-rows tr")).to_have_count(1)
            context.set_offline(False)
            expect(page.locator("#history")).to_contain_text("Enviado", timeout=60000)
            expect(page.locator("#history li")).to_have_count(2)
            with page.expect_download() as download:
                page.click("#export")
            dest = Path(temp) / "pesajes.csv"
            download.value.save_as(str(dest))
            rows = list(csv.reader(dest.read_text(encoding="utf-8-sig").splitlines()))
            assert len(rows) == 3 and any("WEB-042" in row for row in rows)
            weights = client.get(
                "/api/admin/teams/" + group + "/weights", headers=admin
            ).json["weights"]
            estimates = client.get(
                "/api/admin/teams/" + group + "/estimates", headers=admin
            ).json["estimates"]
            assert (
                len(weights) == 2
                and sum(w["tag"] == "WEB-042" and w["kg"] == 410.5 for w in weights)
                == 1
            )
            assert len(estimates) == 1 and estimates[0]["estimate"] == prediction
            expect(panel.locator("#weight-rows")).to_contain_text(
                "WEB-042", timeout=15000
            )
            expect(panel.locator("#estimate-rows")).to_contain_text(
                "WEB-042", timeout=15000
            )
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            panel.close()
            assert not errors, errors
            print(
                f"{engine}: descarga, reapertura sin servidor, foto {prediction:.1f} kg (V1 {reference:.2f}), envío, CSV y panel correctos"
            )
        finally:
            context.close()
            browser.close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["webkit", "chromium"])
    run(parser.parse_args().engine)
