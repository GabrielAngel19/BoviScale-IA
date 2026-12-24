package mx.boviscale.campo.test;

import android.content.Context;
import android.database.sqlite.SQLiteDatabase;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.time.LocalDate;
import java.util.Arrays;
import java.util.UUID;

import mx.boviscale.campo.FieldStore;
import mx.boviscale.campo.FieldStore.Event;
import mx.boviscale.campo.FieldStore.Team;
import mx.boviscale.campo.Trainer;

/** Prueba la cola en una base temporal. No necesita conexión ni datos reales. */
final class TeamChecks {
    private static final String ORIGIN = "https://example.invalid";
    private static final byte[] SECRET = {10, 11, 12};

    private static void require(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }

    private static void seedV1(Context isolated, File root, float[] vector) throws IOException {
        File dbPath = isolated.getDatabasePath("field.db").getCanonicalFile();
        require(!dbPath.exists() && dbPath.toPath().startsWith(root.getCanonicalFile().toPath()),
                "La prueba de migración requiere una base nueva y aislada.");
        try (SQLiteDatabase db = SQLiteDatabase.openOrCreateDatabase(dbPath, null)) {
            db.execSQL("CREATE TABLE captures (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                    + "ranch TEXT NOT NULL, ranch_key TEXT NOT NULL, tag TEXT NOT NULL,"
                    + "captured_on TEXT NOT NULL, kg REAL CHECK (kg BETWEEN 40 AND 1300),"
                    + "girth REAL CHECK (girth BETWEEN 70 AND 300), estimated REAL NOT NULL,"
                    + "model TEXT NOT NULL, vector1 BLOB NOT NULL, vector2 BLOB)");
            db.execSQL("CREATE INDEX by_ranch ON captures(ranch_key, captured_on DESC, id DESC)");
            db.execSQL("INSERT INTO captures (ranch,ranch_key,tag,captured_on,estimated,model,vector1)"
                            + " VALUES ('A','a','privado',?,401,'V1',?)",
                    new Object[]{LocalDate.now().toString(), Trainer.pack(vector)});
            db.setVersion(1);
        }
        File dir = new File(isolated.getFilesDir(), "field-photos");
        Files.createDirectories(dir.toPath());
        Files.write(new File(dir, "000001-1.jpg").toPath(), new byte[]{13});
    }

    private static long add(FieldStore db, String ranch, String tag, int kg, File photo, float[] v)
            throws IOException {
        return db.add(ranch, tag, LocalDate.now().toString(), kg, 0, 400, "V1", photo, null, v, null);
    }

    static void run(Context isolated, File root) throws Exception {
        float[] vector = new float[Trainer.FEATURES];
        vector[0] = 0.75f;
        float[] other = new float[Trainer.FEATURES];
        other[3] = 1.25f;
        File photo = new File(root, "team-photo.jpg");
        Files.write(photo.toPath(), new byte[]{1, 2});
        seedV1(isolated, root, vector);
        Event first;
        long id;
        try (FieldStore db = new FieldStore(isolated)) {
            require(db.entries("A").size() == 1 && db.team("A") == null && db.activeTeams().isEmpty(),
                    "La migración debe conservar los registros sin vincularlos.");
            db.linkTeam(" A ", ORIGIN, SECRET, "group", "phone-1");
            db.weigh(1, 400);
            Team a = db.team("a");
            require(db.samples("A").size() == 1 && a.pending == 0 && db.nextEvent(a) == null,
                    "Un registro anterior a la vinculación se compartió o perdió su foto.");
            try {
                db.linkTeam("B", ORIGIN, SECRET, "group", "phone-1");
                throw new AssertionError("Se permitió reutilizar la misma credencial en dos ranchos.");
            } catch (IllegalArgumentException expected) { /* Ya vinculado. */ }
            db.linkTeam("B", ORIGIN, SECRET, "otro", "phone-2");
            try {
                add(db, "A", "fallo", 400, new File(root, "no-existe.jpg"), vector);
                throw new AssertionError("Se aceptó una captura sin foto.");
            } catch (IOException expected) {
                require(db.team("A").pending == 0 && db.entries("A").size() == 1,
                        "Una captura fallida dejó datos parciales.");
            }
            db.remove(add(db, "A", "sin-peso", 0, photo, vector));
            id = db.add("a", "prueba", LocalDate.now().toString(), 0, 185, 401, "V1",
                    photo, photo, vector, other);
            require(db.nextEvent(a) == null, "Se encoló una captura sin báscula.");
            db.weigh(id, 410);
            first = db.nextEvent(a);
            UUID.fromString(first.uuid);
            require(first.revision == 1 && first.op.equals("upsert") && first.kg == 410
                    && first.girth == 185 && first.tag.equals("prueba")
                    && Arrays.equals(first.vector1, Trainer.pack(vector))
                    && Arrays.equals(first.vector2, Trainer.pack(other)), "Faltan datos del primer envío.");
            db.syncError(a, "Pendiente");
        }

        // Dos conexiones simulan el trabajo en segundo plano y la edición desde la interfaz.
        try (FieldStore job = new FieldStore(isolated); FieldStore ui = new FieldStore(isolated)) {
            Team a = job.team("a"), b = job.team("b");
            require(Arrays.equals(a.secret, SECRET) && a.pending == 1 && a.error.equals("Pendiente")
                    && job.nextEvent(a).uuid.equals(first.uuid), "El reinicio perdió el envío pendiente.");
            add(ui, "B", "prueba", 420, photo, vector);
            Event another = job.nextEvent(b);
            require(another.kg == 420 && another.girth == 0 && another.vector2 == null
                    && !job.acknowledge(b, first), "Se cruzaron dos ranchos.");
            ui.weigh(id, 411);
            require(!job.acknowledge(a, first), "Una respuesta tardía ocultó una corrección.");
            Event corrected = job.nextEvent(a);
            require(corrected.uuid.equals(first.uuid) && corrected.revision == 2 && corrected.kg == 411
                    && job.acknowledge(a, corrected) && !job.acknowledge(a, corrected)
                    && job.team("a").lastSuccess > 0 && job.team("a").error.isEmpty()
                    && job.nextEvent(a) == null, "Fallo al confirmar un reintento.");

            ui.pauseTeam("A", true);
            long personal = add(ui, "A", "privado-pausa", 415, photo, vector);
            ui.weigh(id, 412);
            require(!job.isActive(a) && job.activeTeams().size() == 1 && job.nextEvent(a) == null
                    && job.team("a").pending == 1, "Fallo de pausa.");
            ui.pauseTeam("A", false);
            ui.weigh(personal, 418);
            Event third = job.nextEvent(a);
            ui.remove(id);
            Event removed = job.nextEvent(a);
            require(!job.acknowledge(a, third) && removed.op.equals("delete")
                    && removed.uuid.equals(first.uuid) && removed.revision == 4
                    && removed.tag == null && removed.date == null && removed.kg == 0
                    && removed.girth == 0 && removed.vector1 == null && removed.vector2 == null
                    && job.acknowledge(a, removed) && job.nextEvent(a) == null,
                    "La baja perdió el identificador o llevó datos privados.");

            require(!another.shareTags, "Los aretes deben ser privados por omisión.");
            ui.shareTags("B", true);
            Event shared = job.nextEvent(b);
            require(shared.shareTags && shared.revision == 2 && job.acknowledge(b, shared),
                    "No se compartió la revisión autorizada.");
            ui.shareTags("B", false);
            require(!job.nextEvent(b).shareTags && job.nextEvent(b).revision == 3,
                    "No se programó la retirada del arete.");
            ui.unlinkTeam("b");
            require(job.team("b") == null && !job.isActive(b) && job.entries("B").size() == 1,
                    "Desvincular afectó al historial.");
            ui.linkTeam("B", ORIGIN, SECRET, "otro", "phone-2");
            job.syncError(b, "Respuesta tardía");
            require(job.team("b").pending == 0 && job.team("b").error.isEmpty()
                    && !job.acknowledge(b, another), "Sobrevivieron eventos del vínculo anterior.");
            add(ui, "B", "nuevo", 440, photo, vector);
            require(job.nextEvent(b) == null && job.nextEvent(job.team("B")).kg == 440,
                    "Un trabajo obsoleto leyó datos del nuevo vínculo.");
        }
    }
}
