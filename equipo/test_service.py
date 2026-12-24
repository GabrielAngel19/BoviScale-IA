"""Pruebas del flujo de sincronización con teléfonos y pesajes ficticios."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import secrets
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from equipo.service import create_app
from equipo.test_training import vector
from equipo.training import predict


TEAMS = "/api/admin/teams"
DEVICES = "/api/admin/devices"
REVOKE = "/api/admin/revoke"
MODEL = "/api/admin/model/"
LINK = "/api/link"
EVENTS = "/api/events"


def event(i):
    return dict(uuid=str(uuid4()), revision=1, op="upsert", animal=f"{i:064x}",
                date="2026-01-01", kg=310.0 + 21 * i, girth=150.0 + 4 * i,
                v1=b64encode(vector(i)).decode("ascii"),
                v2=b64encode(vector(500 + i)).decode("ascii") if i % 2 else None,
                encoder="mobilenet-v1")


def delete(row, revision):
    return dict(uuid=row["uuid"], revision=revision, op="delete")


class ServiceTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "prueba.sqlite"
        token = secrets.token_urlsafe(32)
        self.admin_hash = sha256(token.encode()).hexdigest()
        self.admin = {"Authorization": "Bearer " + token}
        self.restart()
        self.group = self.admin_post(TEAMS, name="Rancho A")["group_id"]

    def restart(self):
        self.app = create_app(self.database, self.admin_hash)
        self.app.config.update(TESTING=True, PROPAGATE_EXCEPTIONS=False)
        self.client = self.app.test_client()

    def admin_post(self, path, **body):
        response = self.client.post(path, headers=self.admin, json=body)
        self.assertIn(response.status_code, (200, 201))
        return response.get_json()

    def team(self, group=None):
        response = self.client.get(TEAMS, headers=self.admin)
        self.assertEqual(response.status_code, 200)
        teams = {team["group_id"]: team for team in response.json["teams"]}
        return teams[group or self.group]

    def issue(self, name="Móvil A", group=None):
        result = self.admin_post(DEVICES, group_id=group or self.group, name=name)
        return {"Authorization": "Bearer " + result["code"], "X-Campo-Install": str(uuid4())}

    def link(self, headers):
        response = self.client.post(LINK, headers=headers, json={})
        self.assertEqual(response.status_code, 200)
        info = response.json
        for key in ("group_id", "device_id", "salt"):
            self.assertTrue(info[key])
        return info

    def submit(self, headers, row):
        response = self.client.post(EVENTS, headers=headers, json=row)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["uuid"], row["uuid"])
        self.assertEqual(response.json["revision"], row["revision"])

    def model(self, group=None, status=200):
        response = self.client.get(MODEL + (group or self.group), headers=self.admin)
        self.assertEqual(response.status_code, status)
        return response.data

    def test_weights_are_private_by_group_and_opt_in(self):
        phone = self.issue()
        self.link(phone)
        path = TEAMS + "/" + self.group + "/weights"
        def history():
            return self.client.get(path, headers=self.admin).json["weights"]
        row = event(2)
        self.submit(phone, row)
        for auth in ({}, phone):
            self.assertEqual(self.client.get(path, headers=auth).status_code, 401)
        self.assertEqual(history(), [dict(tag=None, kg=row["kg"], date=row["date"],
                                          device="Móvil A", girth=row["girth"])])
        version = self.team()["version"]
        self.submit(phone, dict(row, revision=2, tag="0042"))
        self.restart()
        self.assertEqual(history()[0]["tag"], "0042")
        self.assertEqual(self.team()["version"], version)
        self.submit(phone, dict(row, revision=3, kg=510, tag="0042"))
        self.assertEqual(history()[0]["kg"], 510)
        other = self.admin_post(TEAMS, name="Otro")["group_id"]
        self.assertEqual(self.client.get(TEAMS+"/"+other+"/weights", headers=self.admin).json["weights"], [])
        self.submit(phone, dict(row, revision=4, kg=510))
        self.submit(phone, dict(row, revision=3, kg=510, tag="0042"))
        self.assertIsNone(history()[0]["tag"])
        self.submit(phone, delete(row, 5))
        self.assertEqual(history(), [])

    def test_live_activity_is_authenticated_ephemeral_and_group_scoped(self):
        phone = self.issue()
        linked = self.link(phone)
        path = TEAMS + "/" + self.group + "/live"
        history_path = TEAMS + "/" + self.group + "/estimates"
        session = str(uuid4())
        row = dict(session=session, phase="estimating", animal=f"{7:064x}", tag=None,
                   date="2026-01-02", kg=None, girth=180.0, estimate=None, model=None)
        self.assertEqual(self.client.post("/api/live", json=row).status_code, 401)
        self.assertEqual(self.client.post("/api/live", headers=phone, json=row).status_code, 200)
        live = self.client.get(path, headers=self.admin).json["activity"]
        self.assertEqual(live[0]["phase"], "estimating")
        self.assertEqual(live[0]["device"], "Móvil A")
        self.assertIsNone(live[0]["tag"])
        self.assertNotIn("photo", live[0])
        done = dict(row, phase="complete", tag="0042", kg=420.0, estimate=397.4, model="Fotos V1")
        self.assertEqual(self.client.post("/api/live", headers=phone, json=done).status_code, 200)
        live = self.client.get(path, headers=self.admin).json["activity"]
        self.assertEqual((live[0]["tag"], live[0]["estimate"], live[0]["kg"]), ("0042", 397.4, 420.0))
        for auth in ({}, phone):
            self.assertEqual(self.client.get(history_path, headers=auth).status_code, 401)
        estimates = self.client.get(history_path, headers=self.admin).json["estimates"]
        self.assertEqual((estimates[0]["tag"], estimates[0]["estimate"], estimates[0]["model"]),
                         ("0042", 397.4, "Fotos V1"))
        self.assertNotIn("v1", estimates[0])
        other = self.admin_post(TEAMS, name="Otro")['group_id']
        self.assertEqual(self.client.get(TEAMS+"/"+other+"/live", headers=self.admin).json["activity"], [])
        self.assertEqual(self.client.get(TEAMS+"/"+other+"/estimates", headers=self.admin).json["estimates"], [])
        self.assertEqual(self.client.post("/api/live", headers=phone,
                                          json={"clear": True, "hide_tags": False}).status_code, 200)
        self.assertEqual(self.client.get(path, headers=self.admin).json["activity"], [])
        estimates = self.client.get(history_path, headers=self.admin).json["estimates"]
        self.assertEqual(estimates[0]["tag"], "0042")
        self.assertEqual(self.client.post("/api/live", headers=phone, json={"clear": True}).status_code, 200)
        estimates = self.client.get(history_path, headers=self.admin).json["estimates"]
        self.assertEqual((len(estimates), estimates[0]["tag"]), (1, None))
        self.client.post("/api/live", headers=phone, json=row)
        self.admin_post(REVOKE, device_id=linked["device_id"])
        self.assertEqual(self.client.get(path, headers=self.admin).json["activity"], [])

    def test_startup_limits_estimates_per_ranch_and_recovers_live_activity(self):
        first = self.link(self.issue())["device_id"]
        other = self.admin_post(TEAMS, name="Otro")['group_id']
        second = self.link(self.issue("Móvil B", other))["device_id"]
        now = int(time.time())
        sessions = [str(uuid4()) for _ in range(1001)]
        live_session = str(uuid4())
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executemany("INSERT INTO estimate_history VALUES(?,?,?,?,?,?,?,?,?,?)", [
                (first, session, f"{i:064x}", None, "2026-01-01", None, None, 350, "Fotos V1", now+i)
                for i, session in enumerate(sessions)
            ] + [
                (second, str(uuid4()), f"{i:064x}", None, "2026-01-01", None, None, 350, "Fotos V1", now)
                for i in range(2)
            ])
            db.execute("INSERT INTO live_status VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                second, live_session, "complete", f"{7:064x}", None, "2026-01-01",
                None, None, 350, "Fotos V1", now))
        self.restart()
        with closing(sqlite3.connect(self.database)) as db:
            counts = dict(db.execute("""
                SELECT d.group_id, COUNT(*) FROM estimate_history h
                JOIN devices d USING(device_id) GROUP BY d.group_id
            """))
            self.assertEqual(counts, {self.group: 1000, other: 3})
            self.assertIsNone(db.execute("SELECT 1 FROM estimate_history WHERE session=?", (sessions[0],)).fetchone())
            self.assertIsNotNone(db.execute("SELECT 1 FROM estimate_history WHERE session=?", (live_session,)).fetchone())

    def test_authorization_pairing_restart_and_revocation(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        phone = self.issue()
        for headers in ({}, phone):
            self.assertIn(self.client.get(TEAMS, headers=headers).status_code, (401, 403))
        self.assertIn(self.client.post(EVENTS, headers=phone, json=event(1)).status_code,
                      (401, 403, 409))
        initial = self.link(phone)
        self.assertEqual(initial["group_id"], self.group)
        self.restart()
        self.assertEqual(self.link(phone), initial)
        other = {**phone, "X-Campo-Install": str(uuid4())}
        self.assertIn(self.client.post(LINK, headers=other, json={}).status_code, (401, 403, 409))
        for headers in ({}, other, {"Authorization": phone["Authorization"]}):
            response = self.client.post(EVENTS, headers=headers, json=event(2))
            self.assertIn(response.status_code, (400, 401, 403, 409, 422))
        self.submit(phone, event(3))
        device = self.team()["devices"][0]
        self.assertTrue(device["active"] and device["linked"] and device["last_seen"])
        self.assertEqual(device["records"], 1)
        self.assertEqual(device["device_id"], initial["device_id"])
        listing = self.client.get(TEAMS, headers=self.admin).get_data(as_text=True)
        for private in (phone["Authorization"][7:], phone["X-Campo-Install"], initial["salt"],
                        event(3)["animal"], event(3)["v1"]):
            self.assertNotIn(private, listing)
        self.admin_post(REVOKE, device_id=device["device_id"])
        self.restart()
        self.assertFalse(self.team()["devices"][0]["active"])
        for path, body in ((LINK, {}), (EVENTS, event(4))):
            self.assertIn(self.client.post(path, headers=phone, json=body).status_code, (401, 403))
        self.assertEqual(self.team()["records"], 1)

    def test_replay_out_of_order_and_delete(self):
        phone = self.issue()
        self.link(phone)
        row = event(1)
        self.submit(phone, row)
        version = self.team()["version"]
        self.submit(phone, row)
        self.assertEqual(self.team()["version"], version)
        changed = dict(row, kg=650.0)
        conflict = self.client.post(EVENTS, headers=phone, json=changed)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(self.team()["version"], version)
        self.submit(phone, dict(changed, revision=3))
        updated = self.team()
        self.assertNotEqual(updated["version"], version)
        self.assertEqual(updated["records"], 1)
        self.submit(phone, dict(row, revision=2))
        self.assertEqual(self.team()["version"], updated["version"])
        self.submit(phone, delete(row, 4))
        self.restart()
        self.submit(phone, delete(row, 4))
        self.submit(phone, dict(changed, revision=3))
        # Puede borrarse una captura todavía sin conexión, antes de su primer envío.
        unseen = event(2)
        self.submit(phone, delete(unseen, 2))
        self.submit(phone, unseen)
        self.assertEqual(self.team()["records"], 0)

    def test_shared_training_isolated_ranches_and_model_withdrawal(self):
        group_b = self.admin_post(TEAMS, name="Rancho B")["group_id"]
        a, b, c = self.issue(), self.issue("Móvil B"), self.issue("Móvil C", group_b)
        first, second, other = (self.link(h) for h in (a, b, c))
        self.assertEqual(first["salt"], second["salt"])
        self.assertNotEqual(first["salt"], other["salt"])
        self.assertNotEqual(first["device_id"], second["device_id"])
        for i in range(4):
            self.submit(a if i < 2 else b, event(i))
        self.model(status=404)
        fifth = event(4)
        self.submit(a, fifth)
        before = self.model()
        report = self.team()["report"]
        for key in ("photos", "photos_base", "tape", "tape_base"):
            self.assertEqual(report[key]["n"], 5)
        self.assertEqual(sorted(d["records"] for d in self.team()["devices"]), [2, 3])
        self.assertIn(self.client.get(MODEL + self.group, headers=a).status_code, (401, 403))
        self.submit(c, dict(event(4), girth=None))
        self.assertEqual(self.team(group_b)["records"], 1)
        self.model(group_b, status=404)
        self.assertEqual(self.model(), before)
        self.submit(a, dict(fifth, revision=2, kg=710.0))
        self.restart()
        after = self.model()
        self.assertNotEqual(predict(before, vector(4)), predict(after, vector(4)))
        self.assertEqual(self.team()["records"], 5)
        self.submit(a, delete(fifth, 3))
        self.assertEqual(self.team()["records"], 4)
        self.model(status=404)
        self.assertEqual(self.team(group_b)["records"], 1)

    def test_duplicate_animal_across_two_phones(self):
        a, b = self.issue(), self.issue("Móvil B")
        self.link(a)
        self.link(b)
        for i in range(4):
            self.submit(a, event(i))
        self.submit(b, dict(event(7), animal=event(0)["animal"], date="2026-01-02"))
        summary = self.team()
        self.assertEqual(summary["records"], 5)
        self.assertEqual(summary["report"]["n"], 4)
        self.model(status=404)

    def test_invalid_samples_are_not_acknowledged(self):
        phone = self.issue()
        self.link(phone)
        row = event(1)
        for changes in (dict(uuid="incorrecto"), dict(revision=0), dict(op="otro"),
                        dict(date="2026-02-30"), dict(animal="arete"), dict(kg=0),
                        dict(girth=301), dict(encoder="otro"), dict(v1="!"),
                        dict(v2=row["v1"])):
            with self.subTest(field=next(iter(changes))):
                result = self.client.post(EVENTS, headers=phone, json=dict(row, **changes))
                self.assertIn(result.status_code, (400, 422))
        self.assertEqual(self.team()["records"], 0)
        self.submit(phone, row)

    def test_failed_fit_rolls_back_and_retry_succeeds(self):
        phone = self.issue()
        self.link(phone)
        for i in range(5):
            self.submit(phone, event(i))
        before, version = self.model(), self.team()["version"]
        pending = event(5)
        with patch("equipo.service.fit", side_effect=RuntimeError("Fallo de prueba")), \
                patch.object(self.app, "log_exception"):
            failed = self.client.post(EVENTS, headers=phone, json=pending)
        self.assertIn(failed.status_code, (500, 503))
        self.restart()
        self.assertEqual(self.team()["version"], version)
        self.assertEqual(self.team()["records"], 5)
        self.assertEqual(self.model(), before)
        self.submit(phone, pending)
        self.submit(phone, pending)
        self.assertEqual(self.team()["records"], 6)
        self.assertEqual(self.team()["report"]["n"], 6)
        self.assertNotEqual(self.model(), before)

    def test_concurrent_retries_share_one_receipt(self):
        phone = self.issue()
        self.link(phone)
        pending = event(1)

        def send():
            response = self.app.test_client().post(EVENTS, headers=phone, json=pending)
            return response.status_code, response.json

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = [pool.submit(send) for _ in range(2)]
        for result in responses:
            status, body = result.result()
            self.assertEqual(status, 200)
            self.assertEqual(body["uuid"], pending["uuid"])
        self.assertEqual(self.team()["records"], 1)


if __name__ == "__main__":
    unittest.main()
