"""Sincronización y entrenamiento por rancho. Un proceso Waitress con volumen SQLite."""
import base64
from contextlib import closing, contextmanager
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from uuid import uuid4

from flask import Flask, abort, request, Response, send_from_directory
from werkzeug.exceptions import HTTPException

from .training import fit, validate_views

HERE = Path(__file__).parent
MAX_BYTES = 16 * 1024
UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
HEX = re.compile(r"[a-f0-9]{64}")
SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
  group_id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, salt TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 0, updated INTEGER, report TEXT NOT NULL, model BLOB
);
CREATE TABLE IF NOT EXISTS devices (
  device_id TEXT PRIMARY KEY, group_id TEXT NOT NULL REFERENCES teams, name TEXT NOT NULL,
  digest TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL, installation TEXT, active INTEGER NOT NULL DEFAULT 1,
  last_seen INTEGER
);
CREATE TABLE IF NOT EXISTS events (
  device_id TEXT NOT NULL REFERENCES devices, uuid TEXT NOT NULL, revision INTEGER NOT NULL,
  sequence INTEGER NOT NULL, animal TEXT, date TEXT, kg REAL, girth REAL, v1 BLOB, v2 BLOB,
  PRIMARY KEY(device_id, uuid)
);
CREATE TABLE IF NOT EXISTS live_status (
  device_id TEXT PRIMARY KEY REFERENCES devices, session TEXT NOT NULL, phase TEXT NOT NULL,
  animal TEXT NOT NULL, tag TEXT, date TEXT NOT NULL, kg REAL, girth REAL,
  estimate REAL, model TEXT, updated INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS estimate_history (
  device_id TEXT NOT NULL REFERENCES devices, session TEXT NOT NULL, animal TEXT NOT NULL,
  tag TEXT, date TEXT NOT NULL, kg REAL, girth REAL, estimate REAL NOT NULL,
  model TEXT NOT NULL, updated INTEGER NOT NULL, PRIMARY KEY(device_id, session)
);
CREATE INDEX IF NOT EXISTS device_team ON devices(group_id);
CREATE INDEX IF NOT EXISTS recent ON events(device_id, date DESC, sequence DESC);
CREATE INDEX IF NOT EXISTS estimate_recent ON estimate_history(device_id, updated DESC);
"""


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def obj(*keys):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != set(keys):
        abort(400, "Revisa los campos del envío.")
    return data


def checked(value, regex):
    if not isinstance(value, str) or not regex.fullmatch(value):
        abort(400, "Identificador no válido.")
    return value


def alias(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 40 or not value.isprintable():
        abort(400, "Usa un alias de 1 a 40 caracteres.")
    return value.strip()


def event():
    common = ("uuid", "revision", "op")
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get("op") not in ("upsert", "delete"):
        abort(400, "Operación no válida.")
    uid = checked(data.get("uuid"), UUID)
    rev = data.get("revision")
    if type(rev) is not int or not 1 <= rev <= 2147483647:
        abort(400, "Revisión no válida.")
    if data["op"] == "delete":
        obj(*common)
        return uid, rev, (None,) * 7
    optional = ("tag",) if "tag" in data else ()
    obj(*common, "animal", "date", "kg", "girth", "v1", "v2", "encoder", *optional)
    tag = data.get("tag")
    if optional and (not isinstance(tag, str) or not tag.strip() or len(tag) > 80
                     or any(ord(c) < 32 or 127 <= ord(c) <= 159 or 0xd800 <= ord(c) <= 0xdfff for c in tag)):
        abort(422, "Arete inválido.")
    animal = checked(data["animal"], HEX)
    kg, cm = data["kg"], data["girth"]
    try:
        day = date.fromisoformat(data["date"]).isoformat()
        if (data["encoder"] != "mobilenet-v1" or day != data["date"]
                or type(kg) not in (float, int) or not 40 <= kg <= 1300
                or cm is not None and (type(cm) not in (float, int) or not 70 <= cm <= 300)):
            raise ValueError
        first = base64.b64decode(data["v1"], validate=True)
        second = None if data["v2"] is None else base64.b64decode(data["v2"], validate=True)
        validate_views(first, second)
    except (TypeError, ValueError, OverflowError):
        abort(422, "Revisa la fecha, la báscula y los datos de la imagen.")
    return uid, rev, (animal, day, kg, cm, first, second, tag)


def create_app(db_path, admin_hash):
    if not HEX.fullmatch(admin_hash):
        raise ValueError("Falta la huella de la clave de administración.")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BYTES

    @contextmanager
    def database(write=False):
        with closing(sqlite3.connect(db_path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    with closing(sqlite3.connect(db_path)) as db:
        db.executescript(SCHEMA)
        if "can_download" not in {col[1] for col in db.execute("PRAGMA table_info(devices)")}:
            db.execute("ALTER TABLE devices ADD COLUMN can_download INTEGER NOT NULL DEFAULT 0")
        if "tag" not in {col[1] for col in db.execute("PRAGMA table_info(events)")}:
            db.execute("ALTER TABLE events ADD COLUMN tag TEXT")
        db.execute("""
            INSERT OR IGNORE INTO estimate_history
            SELECT device_id,session,animal,tag,date,kg,girth,estimate,model,updated
            FROM live_status
            WHERE phase='complete' AND estimate IS NOT NULL AND model IS NOT NULL AND updated>=?
        """, (int(time.time()) - 3600,))
        db.execute("""
            DELETE FROM estimate_history WHERE rowid IN (
                SELECT rid FROM (
                    SELECT h.rowid AS rid, ROW_NUMBER() OVER (
                        PARTITION BY d.group_id ORDER BY h.updated DESC, h.rowid DESC
                    ) AS position
                    FROM estimate_history h JOIN devices d USING(device_id)
                ) WHERE position > 1000)
        """)
        db.commit()

    @app.after_request
    def private(response):
        response.headers.update({
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; form-action 'none'; frame-ancestors 'none'; "
                                       "base-uri 'none'; object-src 'none'",
        })
        if request.path.startswith("/campo/"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; "
                "img-src 'self' blob:; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; "
                "base-uri 'none'; object-src 'none'")
        return response

    @app.errorhandler(HTTPException)
    def error(exc):
        return {"error": exc.description if exc.code != 500 else "Reintenta más tarde."}, exc.code

    @app.errorhandler(sqlite3.Error)
    def unavailable(_):
        return {"error": "Almacenamiento no disponible. Reintenta más tarde."}, 503

    @app.get("/")
    @app.get("/panel.css")
    @app.get("/panel.js")
    def panel():
        return send_from_directory(HERE, request.path[1:] or "panel.html")

    @app.get("/campo/")
    @app.get("/campo/<path:asset>")
    def field_app(asset="index.html"):
        return send_from_directory(HERE / "campo_dist", asset)

    @app.get("/healthz")
    def health():
        with database() as db:
            db.execute("SELECT 1 FROM teams LIMIT 1")
        return {"status": "ok", "service": "campo-equipo"}

    def token_hash():
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer ") or not 32 <= len(authorization[7:]) <= 128:
            abort(401, "Revisa la clave.")
        return digest(authorization[7:])

    @app.before_request
    def admin():
        if request.path.startswith("/api/admin/") and not secrets.compare_digest(token_hash(), admin_hash):
            abort(401, "Revisa la clave de administración.")

    @app.post("/api/admin/teams")
    def create_team():
        name = alias(obj("name")["name"])
        group = str(uuid4())
        with database(True) as db:
            try:
                db.execute("INSERT INTO teams(group_id,name,salt,report) VALUES(?,?,?,?)",
                           (group, name, secrets.token_hex(32), json.dumps(fit([])[0])))
            except sqlite3.IntegrityError:
                abort(409, "Elige un alias diferente para este rancho.")
        return {"group_id": group}, 201

    @app.get("/api/admin/teams")
    def teams():
        result = []
        with database() as db:
            for team in db.execute("SELECT group_id,name,version,updated,report FROM teams ORDER BY name"):
                info = dict(team)
                info["report"] = json.loads(info["report"])
                devices = []
                for row in db.execute("""
                     SELECT d.device_id,d.name,d.last_seen,d.active,d.installation IS NOT NULL linked,
                            d.expires, COUNT(e.kg) records
                     FROM devices d LEFT JOIN events e ON e.device_id=d.device_id
                     WHERE d.group_id=? GROUP BY d.device_id ORDER BY d.rowid""", (team["group_id"],)):
                    device = dict(row)
                    device["linked"] = bool(row["linked"])
                    device["active"] = bool(row["active"] and (row["linked"] or row["expires"] > time.time()))
                    devices.append(device)
                info.update(devices=devices, records=sum(d["records"] for d in devices))
                result.append(info)
        return {"teams": result}

    @app.get("/api/admin/teams/<group>/weights")
    def weights(group):
        checked(group, UUID)
        with database() as db:
            if not db.execute("SELECT 1 FROM teams WHERE group_id=?", (group,)).fetchone():
                abort(404, "No se encontró el rancho.")
            rows = db.execute("""
                SELECT e.tag, e.date, e.kg, e.girth, d.name AS device
                FROM events e JOIN devices d USING(device_id)
                WHERE d.group_id=? AND e.kg IS NOT NULL
                ORDER BY e.date DESC, e.sequence DESC""", (group,))
            return {"weights": [dict(row) for row in rows]}

    @app.get("/api/admin/teams/<group>/live")
    def live(group):
        checked(group, UUID)
        cutoff = int(time.time()) - 3600
        with database(True) as db:
            team = db.execute("SELECT version FROM teams WHERE group_id=?", (group,)).fetchone()
            if not team:
                abort(404, "No se encontró el rancho.")
            db.execute("DELETE FROM live_status WHERE updated<?", (cutoff,))
            rows = db.execute("""
                SELECT l.session,l.phase,l.animal,l.tag,l.date,l.kg,l.girth,l.estimate,l.model,
                       l.updated,d.device_id,d.name AS device
                FROM live_status l JOIN devices d USING(device_id)
                WHERE d.group_id=? AND d.active=1 ORDER BY l.updated DESC""", (group,))
            history = db.execute("""SELECT COUNT(*),MAX(h.rowid) FROM estimate_history h
                                    JOIN devices d USING(device_id) WHERE d.group_id=?""", (group,)).fetchone()
            return {"activity": [dict(row) for row in rows], "version": team["version"],
                    "history_mark": f"{history[0]}-{history[1]}"}

    @app.get("/api/admin/teams/<group>/estimates")
    def estimates(group):
        checked(group, UUID)
        cutoff = int(time.time()) - 30 * 24 * 3600
        with database(True) as db:
            if not db.execute("SELECT 1 FROM teams WHERE group_id=?", (group,)).fetchone():
                abort(404, "No se encontró el rancho.")
            db.execute("DELETE FROM estimate_history WHERE updated<?", (cutoff,))
            rows = db.execute("""
                SELECT h.tag,h.date,h.kg,h.girth,h.estimate,h.model,h.updated,d.name AS device
                FROM estimate_history h JOIN devices d USING(device_id)
                WHERE d.group_id=? ORDER BY h.updated DESC LIMIT 1000""", (group,))
            return {"estimates": [dict(row) for row in rows], "retention_days": 30}

    @app.post("/api/admin/devices")
    def invite():
        raw = request.get_json(silent=True)
        optional = ("can_download",) if isinstance(raw, dict) and "can_download" in raw else ()
        data = obj("group_id", "name", *optional)
        can_download = data.get("can_download", False)
        if type(can_download) is not bool:
            abort(400, "Revisa el permiso de descarga.")
        group = checked(data["group_id"], UUID)
        device = str(uuid4())
        code = "BS1-" + secrets.token_urlsafe(32)
        with database(True) as db:
            if not db.execute("SELECT 1 FROM teams WHERE group_id=?", (group,)).fetchone():
                abort(404, "No se encontró el grupo.")
            db.execute("INSERT INTO devices(device_id,group_id,name,digest,expires,can_download) VALUES(?,?,?,?,?,?)",
                       (device, group, alias(data["name"]), digest(code), int(time.time()) + 48 * 3600, can_download))
        return {"code": code, "device_id": device}, 201

    @app.post("/api/admin/revoke")
    def revoke():
        device = checked(obj("device_id")["device_id"], UUID)
        with database(True) as db:
            if not db.execute("UPDATE devices SET active=0 WHERE device_id=?", (device,)).rowcount:
                abort(404, "No se encontró el dispositivo.")
            db.execute("DELETE FROM live_status WHERE device_id=?", (device,))
        return {"ok": True}

    @app.get("/api/admin/model/<group>")
    def download(group):
        with database() as db:
            row = db.execute("SELECT model,version FROM teams WHERE group_id=?", (checked(group, UUID),)).fetchone()
            if not row or row["model"] is None:
                abort(404, "Aún no hay ajuste.")
            return Response(row["model"], mimetype="application/octet-stream",
                            headers={"Content-Disposition": f'attachment; filename="campo-{group}-v{row["version"]}.npz"'})

    def authenticate(db, linking=False):
        hashed = token_hash()
        installation = request.headers.get("X-Campo-Install", "")
        row = db.execute("SELECT * FROM devices WHERE digest=? AND active=1", (hashed,)).fetchone()
        if not row or not UUID.fullmatch(installation):
            abort(401, "Código o teléfono no autorizado.")
        if row["installation"] is None:
            if not linking or row["expires"] <= time.time():
                abort(403, "Pide un código nuevo.")
            db.execute("UPDATE devices SET installation=? WHERE device_id=?", (installation, row["device_id"]))
        elif row["installation"] != installation:
            abort(403, "Ese código ya está vinculado.")
        db.execute("UPDATE devices SET last_seen=? WHERE device_id=?", (int(time.time()), row["device_id"]))
        return row["device_id"], row["group_id"]

    @app.post("/api/link")
    def link():
        with database(True) as db:
            device, group = authenticate(db, True)
            obj()
            team = db.execute("SELECT salt,teams.name,can_download FROM teams JOIN devices USING(group_id) "
                              "WHERE device_id=?", (device,)).fetchone()
        return {"device_id": device, "group_id": group, "salt": team["salt"],
                "name": team["name"], "can_download": bool(team["can_download"])}

    @app.get("/api/field/ranch")
    def field_ranch():
        with database(True) as db:
            device, group = authenticate(db)
            if not db.execute("SELECT can_download FROM devices WHERE device_id=?", (device,)).fetchone()[0]:
                abort(403, "Este código solo permite enviar capturas.")
            # Los aretes compartidos para el panel no pasan a otros teléfonos.
            weights = db.execute("""
                SELECT e.uuid AS id,e.device_id,substr(e.animal,1,12) AS animal,e.date,e.kg,e.girth
                FROM events e JOIN devices d USING(device_id)
                WHERE d.group_id=? AND e.kg IS NOT NULL ORDER BY e.date DESC,e.sequence DESC""", (group,))
            cutoff = int(time.time()) - 30 * 24 * 3600
            history = db.execute("""
                SELECT h.session AS id,h.device_id,substr(h.animal,1,12) AS animal,h.date,h.kg,h.girth,
                       h.estimate,h.model FROM estimate_history h JOIN devices d USING(device_id)
                WHERE d.group_id=? AND h.updated>=? ORDER BY h.updated DESC LIMIT 1000""", (group, cutoff))
            return {"group_id": group, "weights": [dict(row) for row in weights],
                    "estimates": [dict(row) for row in history]}

    @app.post("/api/events")
    def ingest():
        # ACK solo después del COMMIT de la medición, informe y candidato. Si la
        # respuesta se pierde, el mismo UUID y revisión no cuentan dos veces.
        with database(True) as db:
            device, group = authenticate(db)
            uid, rev, payload = event()
            old = db.execute("SELECT revision,animal,date,kg,girth,v1,v2,tag FROM events "
                             "WHERE device_id=? AND uuid=?", (device, uid)).fetchone()
            if old and rev == old["revision"] and old[1:] != payload:
                abort(409, "Revisión en conflicto.")
            if old and rev > old["revision"] and old["animal"] is None and payload[0] is not None:
                abort(409, "Registro retirado.")
            if old and rev > old["revision"] and old[1:-1] == payload[:-1]:
                # Compartir u ocultar un arete no altera la selección del pesaje más reciente.
                db.execute("UPDATE events SET revision=?,tag=? WHERE device_id=? AND uuid=?",
                           (rev, payload[-1], device, uid))
            elif not old or rev > old["revision"]:
                version = db.execute("SELECT version+1 FROM teams WHERE group_id=?", (group,)).fetchone()[0]
                db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (device, uid, rev, version, *payload))
                rows = db.execute("""
                    SELECT animal,date,kg,girth,v1,v2 FROM events JOIN devices USING(device_id)
                    WHERE group_id=? AND kg IS NOT NULL ORDER BY date DESC, sequence DESC""", (group,))
                with closing(rows):
                    report, model = fit(rows)
                db.execute("UPDATE teams SET report=?,model=?,version=?,updated=? WHERE group_id=?",
                           (json.dumps(report, allow_nan=False), model, version, int(time.time()), group))
        return {"uuid": uid, "revision": rev}

    @app.post("/api/live")
    def ingest_live():
        with database(True) as db:
            device, group = authenticate(db)
            data = request.get_json(silent=True)
            if isinstance(data, dict) and data.get("clear") is True:
                if set(data) not in ({"clear"}, {"clear", "hide_tags"}):
                    abort(400, "Revisa la solicitud de limpieza.")
                hide_tags = data.get("hide_tags", True)
                if type(hide_tags) is not bool:
                    abort(400, "La opción de aretes no es válida.")
                db.execute("DELETE FROM live_status WHERE device_id=?", (device,))
                if hide_tags:
                    db.execute("UPDATE estimate_history SET tag=NULL WHERE device_id=?", (device,))
                return {"ok": True}
            keys = ("session", "phase", "animal", "tag", "date", "kg", "girth", "estimate", "model")
            if not isinstance(data, dict) or set(data) not in (set(keys), set(keys) | {"captured_at"}):
                abort(400, "Revisa los campos de actividad.")
            session = checked(data["session"], UUID)
            phase = data["phase"]
            if phase not in ("estimating", "complete", "failed"):
                abort(400, "Estado de estimación no válido.")
            animal = checked(data["animal"], HEX)
            tag = data["tag"]
            if tag is not None and (not isinstance(tag, str) or not tag.strip() or len(tag) > 80
                                    or any(ord(c) < 32 or 127 <= ord(c) <= 159 or 0xd800 <= ord(c) <= 0xdfff for c in tag)):
                abort(422, "Arete inválido.")
            try:
                day = date.fromisoformat(data["date"]).isoformat()
                kg, cm, estimate, model = data["kg"], data["girth"], data["estimate"], data["model"]
                if (day != data["date"]
                        or kg is not None and (type(kg) not in (int, float) or not 40 <= kg <= 1300)
                        or cm is not None and (type(cm) not in (int, float) or not 70 <= cm <= 300)
                        or estimate is not None and (type(estimate) not in (int, float) or not 40 <= estimate <= 1300)
                        or model is not None and (not isinstance(model, str) or not 1 <= len(model) <= 80 or not model.isprintable())
                        or phase == "complete" and (estimate is None or model is None)
                        or phase != "complete" and (estimate is not None or model is not None)):
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                abort(422, "Revisa la fecha y las medidas de la estimación.")
            now = int(time.time())
            captured = data.get("captured_at", now)
            if type(captured) is not int or captured < 1 or captured > now + 300:
                abort(422, "Comprueba la fecha y la hora del teléfono.")
            updated = min(now, captured)
            payload = (device, session, animal, tag.strip() if tag else None, day, kg, cm, estimate, model, updated)
            if updated >= now - 90:
                db.execute("""
                INSERT INTO live_status VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(device_id) DO UPDATE SET session=excluded.session,phase=excluded.phase,
                    animal=excluded.animal,tag=excluded.tag,date=excluded.date,kg=excluded.kg,
                    girth=excluded.girth,estimate=excluded.estimate,model=excluded.model,updated=excluded.updated
                WHERE live_status.updated<=excluded.updated
                  AND NOT (live_status.session=excluded.session AND live_status.phase='complete'
                           AND excluded.phase!='complete')""", (device, session, phase, *payload[2:]))
            if phase == "complete":
                db.execute("INSERT OR IGNORE INTO estimate_history VALUES(?,?,?,?,?,?,?,?,?,?)", payload)
                db.execute("DELETE FROM estimate_history WHERE updated<?", (now - 30 * 24 * 3600,))
                db.execute("""
                    DELETE FROM estimate_history WHERE rowid IN (
                        SELECT h.rowid FROM estimate_history h JOIN devices d USING(device_id)
                        WHERE d.group_id=? ORDER BY h.updated DESC LIMIT -1 OFFSET 1000)""", (group,))
        return {"session": session, "phase": phase}


    return app

if __name__ == "__main__":
    from waitress import serve

    os.umask(0o077)
    mount = Path(os.environ["RAILWAY_VOLUME_MOUNT_PATH"])
    if not mount.is_dir() or not mount.is_absolute():
        raise RuntimeError("Falta el volumen de Equipo.")
    directory = mount / "campo"
    directory.mkdir(mode=0o700, exist_ok=True)
    if os.geteuid() == 0:
        # El volumen nuevo pertenece a root. El servidor escucha sin privilegios.
        if mount == Path("/data") and os.path.ismount(mount) and not (mount.stat().st_mode & 0o001):
            os.chown(mount, 10001, 10001)
        os.chown(directory, 10001, 10001)
        os.setgroups([])
        os.setgid(10001)
        os.setuid(10001)
    serve(create_app(directory / "campo.sqlite", os.environ["CAMPO_ADMIN_SHA256"]),
          host="0.0.0.0", port=int(os.getenv("PORT", "8080")), threads=4,
          max_request_body_size=MAX_BYTES, expose_tracebacks=False)
