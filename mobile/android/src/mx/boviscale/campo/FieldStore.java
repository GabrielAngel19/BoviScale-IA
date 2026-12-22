package mx.boviscale.campo;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.io.BufferedOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/** Historial privado. La única salida de datos es el ZIP solicitado por el usuario. */
public final class FieldStore extends SQLiteOpenHelper {
    private static final String ORDER = "captured_on DESC, id DESC";
    private static final String HEADER =
            "id,ranch,animal_id,cattle_type,captured_on,model,photo_count,girth_cm,"
            + "estimated_height_cm,estimated_girth_cm,estimated_kg,scale_kg,weighed_on,"
            + "comparison_status,signed_error_kg,absolute_error_pct,within_10_pct,notes,photo_1,photo_2";
    private final File photos;

    public FieldStore(Context context) {
        super(context.getApplicationContext(), "field.db", null, 1);
        photos = new File(context.getFilesDir(), "field-photos");
    }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE captures (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                + "ranch TEXT NOT NULL, ranch_key TEXT NOT NULL, tag TEXT NOT NULL,"
                + "captured_on TEXT NOT NULL, kg REAL CHECK (kg BETWEEN 40 AND 1300),"
                + "girth REAL CHECK (girth BETWEEN 70 AND 300), estimated REAL NOT NULL,"
                + "model TEXT NOT NULL, vector1 BLOB NOT NULL, vector2 BLOB)");
        db.execSQL("CREATE INDEX by_ranch ON captures(ranch_key, captured_on DESC, id DESC)");
    }

    @Override public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        throw new IllegalStateException("Falta la migración del historial local.");
    }

    private static String key(String value) {
        return value == null ? "" : value.trim().toLowerCase(Locale.ROOT);
    }

    private static File photo(File dir, long id, int index) {
        return new File(dir, String.format(Locale.ROOT, "%06d-%d.jpg", id, index));
    }

    public static final class Entry {
        public final long id;
        public final String tag, date, model;
        public final double kg, girth, estimated;
        public final File first, second;
        private final String ranch;

        private Entry(Cursor c, File photos) {
            id = c.getLong(0);
            ranch = c.getString(1);
            tag = c.getString(2);
            date = c.getString(3);
            model = c.getString(4);
            kg = c.isNull(5) ? 0 : c.getDouble(5);
            girth = c.isNull(6) ? 0 : c.getDouble(6);
            estimated = c.getDouble(7);
            first = photo(photos, id, 1);
            second = c.getInt(8) == 0 ? null : photo(photos, id, 2);
        }
    }

    private static void checkWeight(double kg) {
        if (!(kg >= 40 && kg <= 1300)) {
            throw new IllegalArgumentException("El peso de báscula debe estar entre 40 y 1300 kg.");
        }
    }

    private static void copyPhoto(File input, File target) throws IOException {
        if (!input.isFile() || input.length() < 1 || input.length() > 8 * 1024 * 1024) {
            throw new IOException("Comprueba la foto. El límite es de 8 MiB por vista.");
        }
        Files.copy(input.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING);
    }

    public synchronized long add(String ranch, String tag, String date, double weightKg,
                                 double girthCm, double estimatedKg, String model,
                                 File jpeg1, File jpeg2, float[] first, float[] second) throws IOException {
        if (key(ranch).isEmpty() || key(tag).isEmpty()) {
            throw new IllegalArgumentException("Indica el rancho y el arete.");
        }
        if (jpeg1 == null || first == null || (jpeg2 == null) != (second == null)) {
            throw new IllegalArgumentException("Faltan datos de una fotografía.");
        }
        if (weightKg != 0) checkWeight(weightKg);
        if (girthCm != 0 && !(girthCm >= 70 && girthCm <= 300)) {
            throw new IllegalArgumentException("Usa un perímetro entre 70 y 300 cm.");
        }
        if (!Double.isFinite(estimatedKg) || estimatedKg <= 0 || key(model).isEmpty()) {
            throw new IllegalArgumentException("La estimación no es válida.");
        }
        ContentValues row = new ContentValues();
        row.put("ranch", ranch.trim());
        row.put("ranch_key", key(ranch));
        row.put("tag", tag.trim());
        row.put("captured_on", LocalDate.parse(date).toString());
        row.put("estimated", estimatedKg);
        row.put("model", model.trim());
        if (weightKg != 0) row.put("kg", weightKg);
        if (girthCm != 0) row.put("girth", girthCm);
        row.put("vector1", Trainer.pack(first));
        if (second != null) row.put("vector2", Trainer.pack(second));

        Files.createDirectories(photos.toPath());
        SQLiteDatabase db = getWritableDatabase();
        long id = -1;
        db.beginTransaction();
        try {
            try {
                id = db.insertOrThrow("captures", null, row);
                copyPhoto(jpeg1, photo(photos, id, 1));
                if (jpeg2 != null) copyPhoto(jpeg2, photo(photos, id, 2));
                db.setTransactionSuccessful();
            } finally {
                db.endTransaction();
            }
        } catch (IOException | RuntimeException failure) {
            if (id > 0) {
                photo(photos, id, 1).delete();
                photo(photos, id, 2).delete();
            }
            throw failure;
        }
        return id;
    }

    public synchronized void weigh(long id, double kg) {
        checkWeight(kg);
        ContentValues values = new ContentValues();
        values.put("kg", kg);
        int count = getWritableDatabase().update("captures", values, "id=? AND captured_on=?",
                new String[]{Long.toString(id), LocalDate.now().toString()});
        if (count != 1) throw new IllegalArgumentException("Solo puedes pesar capturas de hoy.");
    }

    public synchronized void remove(long id) {
        getWritableDatabase().delete("captures", "id=?", new String[]{Long.toString(id)});
        for (int i = 1; i <= 2; i++) {
            File image = photo(photos, id, i);
            if (image.exists() && !image.delete()) {
                throw new IllegalStateException("No se pudo eliminar una fotografía del teléfono.");
            }
        }
    }

    public synchronized List<Entry> entries(String ranch) {
        List<Entry> result = new ArrayList<>();
        // Evitar leer los vectores visuales para mostrar el historial.
        String sql = "SELECT id,ranch,tag,captured_on,model,kg,girth,estimated,vector2 IS NOT NULL "
                + "FROM captures WHERE ranch_key=? ORDER BY " + ORDER;
        try (Cursor c = getReadableDatabase().rawQuery(sql, new String[]{key(ranch)})) {
            while (c.moveToNext()) result.add(new Entry(c, photos));
        }
        return result;
    }

    public synchronized List<String> ranches() {
        List<String> result = new ArrayList<>();
        String sql = "SELECT ranch FROM captures WHERE id IN "
                + "(SELECT MAX(id) FROM captures GROUP BY ranch_key) ORDER BY id DESC";
        try (Cursor c = getReadableDatabase().rawQuery(sql, null)) {
            while (c.moveToNext()) result.add(c.getString(0));
        }
        return result;
    }

    public synchronized List<Trainer.Sample> samples(String ranch) {
        List<Trainer.Sample> result = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        String sql = "SELECT id,tag,kg,girth,vector1,vector2 FROM captures "
                + "WHERE ranch_key=? AND kg IS NOT NULL ORDER BY " + ORDER;
        try (Cursor c = getReadableDatabase().rawQuery(sql, new String[]{key(ranch)})) {
            while (result.size() < Trainer.MAX && c.moveToNext()) {
                long id = c.getLong(0);
                String tag = c.getString(1);
                if (!photo(photos, id, 1).isFile() || !seen.add(key(tag))) continue;
                float[] first = Trainer.unpack(c.getBlob(4));
                float[] second = c.isNull(5) || !photo(photos, id, 2).isFile()
                        ? null : Trainer.unpack(c.getBlob(5));
                result.add(new Trainer.Sample(tag, first, second, c.getDouble(2),
                        c.isNull(3) ? 0 : c.getDouble(3)));
            }
        }
        return result;
    }

    private static String text(String value) {
        // El importador del piloto revierte la protección de fórmulas de hoja de cálculo.
        if (!value.isEmpty() && "=+-@".indexOf(value.charAt(0)) >= 0) value = "'" + value;
        return "\"" + value.replace("\"", "\"\"") + "\"";
    }

    private static String csvLine(Entry e) {
        boolean weighed = e.kg > 0;
        double diff = e.estimated - e.kg;
        double error = weighed ? Math.abs(diff) / e.kg * 100 : 0;
        return String.join(",", Long.toString(e.id), text(e.ranch), text(e.tag), "", e.date,
                text(e.model), e.second == null ? "1" : "2", e.girth == 0 ? "" : Double.toString(e.girth),
                "", "", Double.toString(e.estimated), weighed ? Double.toString(e.kg) : "",
                weighed ? e.date : "", weighed ? "matched" : "pending",
                weighed ? String.format(Locale.ROOT, "%.3f", diff) : "",
                weighed ? String.format(Locale.ROOT, "%.4f", error) : "",
                weighed ? (error <= 10 + 1e-9 ? "True" : "False") : "", "",
                "fotos/" + e.first.getName(), e.second == null ? "" : "fotos/" + e.second.getName());
    }

    private static void writePhoto(ZipOutputStream zip, File file) throws IOException {
        zip.putNextEntry(new ZipEntry("fotos/" + file.getName()));
        Files.copy(file.toPath(), zip);
        zip.closeEntry();
    }

    /** Exporta el historial completo del rancho. Los vectores de entrenamiento se quedan en el móvil. */
    public synchronized void export(String ranch, OutputStream stream) throws IOException {
        List<Entry> records = entries(ranch);
        if (records.isEmpty()) throw new IOException("Este rancho aún no tiene capturas.");
        try (ZipOutputStream zip = new ZipOutputStream(new BufferedOutputStream(stream))) {
            zip.putNextEntry(new ZipEntry("pesajes-piloto.csv"));
            zip.write(("\uFEFF" + HEADER + "\r\n").getBytes(StandardCharsets.UTF_8));
            for (Entry e : records) {
                zip.write((csvLine(e) + "\r\n").getBytes(StandardCharsets.UTF_8));
            }
            zip.closeEntry();
            zip.setLevel(0);
            for (Entry e : records) {
                writePhoto(zip, e.first);
                if (e.second != null) writePhoto(zip, e.second);
            }
        }
    }
}
