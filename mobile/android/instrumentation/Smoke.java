package mx.boviscale.campo.test;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.content.ContextWrapper;
import android.database.DatabaseErrorHandler;
import android.database.sqlite.SQLiteDatabase;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.os.Bundle;
import android.util.Log;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.LocalDate;
import java.util.List;
import java.util.UUID;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

import mx.boviscale.campo.FieldStore;
import mx.boviscale.campo.Trainer;
import mx.boviscale.campo.Vision;

/** Instrumentación sin interfaz, independiente del APK distribuido. */
public final class Smoke extends Instrumentation {
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
            Context app = getTargetContext();
            File root = Files.createTempDirectory(app.getCacheDir().toPath(), "bovi-smoke-").toFile();
            try {
                runChecks(app, root);
            } finally {
                removeTestFiles(root);
            }
            result.putString("stream", "OK · ONNX, 6 JPEG, SQLite, ajuste, recarga, ZIP, migración y cola de equipo");
            finish(Activity.RESULT_OK, result);
        } catch (Throwable failure) {
            result.putString("stream", "ERROR · " + Log.getStackTraceString(failure));
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    /** SQLiteOpenHelper usa openOrCreateDatabase o getDatabasePath según la versión. */
    private static final class Isolated extends ContextWrapper {
        private final File root;

        Isolated(Context target, File root) {
            super(target);
            this.root = root;
        }

        @Override public Context getApplicationContext() { return this; }
        @Override public File getFilesDir() { return root; }
        @Override public File getDatabasePath(String name) { return new File(root, "test.db"); }
        @Override public SQLiteDatabase openOrCreateDatabase(String name, int mode, SQLiteDatabase.CursorFactory factory) {
            return SQLiteDatabase.openOrCreateDatabase(getDatabasePath(name), factory);
        }
        @Override public SQLiteDatabase openOrCreateDatabase(String name, int mode,
                SQLiteDatabase.CursorFactory factory, DatabaseErrorHandler handler) {
            return SQLiteDatabase.openOrCreateDatabase(getDatabasePath(name).getAbsolutePath(), factory, handler);
        }
    }

    private static void runChecks(Context app, File root) throws Exception {
        String ranch = "test-" + UUID.randomUUID();
        Context isolated = new Isolated(app, root);
        float[] query;
        try (Vision vision = new Vision(app); FieldStore store = new FieldStore(isolated)) {
            require(new File(store.getWritableDatabase().getPath()).getCanonicalFile().getParentFile()
                    .equals(root.getCanonicalFile()), "La base no está aislada.");
            for (int i = 0; i < 5; i++) {
                File jpeg = synthetic(root, i);
                float[] x = vision.encode(jpeg);
                double estimate = vision.predict(x, null);
                require(x.length == Trainer.FEATURES && validWeight(estimate), "Fallo de MobileNet.");
                long id = store.add(ranch, "A-" + i, LocalDate.now().toString(), 340 + i*25, 165 + i*6,
                        estimate, "field-bandas-v1", jpeg, null, x, null);
                require(id > 0, "Fallo de registro.");
            }
            query = vision.encode(synthetic(root, 5));
        }
        try (FieldStore store = new FieldStore(isolated)) {
            List<Trainer.Sample> training = store.samples(ranch);
            require(training.size() == 5 && store.entries(ranch).size() == 5, "Faltan registros.");
            Trainer.Model model = Trainer.fit(training);
            require(model.photos.n == 5 && model.tape.n == 5 &&
                    Double.isFinite(model.photos.maeKg) && Double.isFinite(model.tape.maeKg), "Fallo de validación.");
            double photo = model.predict(query, null, 0);
            double tape = model.predict(query, null, 193);
            require(validWeight(photo) && validWeight(tape), "Predicción inválida.");
            File path = new File(root, "ajuste.bin");
            model.save(path);
            Trainer.Model loaded = Trainer.load(path);
            require(loaded.contains("A-4") && !loaded.contains("A-5")
                    && photo == loaded.predict(query, null, 0) && tape == loaded.predict(query, null, 193),
                    "El ajuste recargado no coincide.");
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            store.export(ranch, bytes);
            verifyZip(bytes.toByteArray(), ranch);
        }
        TeamChecks.run(new Isolated(app, Files.createTempDirectory(root.toPath(), "team-test-").toFile()), root);
    }

    private static boolean validWeight(double kg) {
        return kg >= 40 && kg <= 1300;
    }

    private static File synthetic(File root, int i) throws IOException {
        File path = new File(root, "synthetic-" + i + ".jpg");
        Bitmap image = Bitmap.createBitmap(320 + 17*i, 240, Bitmap.Config.ARGB_8888);
        try (FileOutputStream out = new FileOutputStream(path)) {
            Canvas canvas = new Canvas(image);
            canvas.drawColor(Color.rgb(25*i, 160, 200-30*i));
            Paint paint = new Paint();
            paint.setColor(Color.rgb(200, 30*i, 80));
            canvas.drawCircle(50 + i*47, 100, 32 + 9*i, paint);
            paint.setColor(Color.WHITE);
            canvas.drawRect(4 + 10*i, 145, 175 + 30*i, 203, paint);
            require(image.compress(Bitmap.CompressFormat.JPEG, 90, out), "Fallo de compresión.");
        } finally {
            image.recycle();
        }
        return path;
    }

    private static void verifyZip(byte[] bytes, String ranch) throws IOException {
        int photos = 0, csv = 0;
        try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(bytes))) {
            for (ZipEntry entry; (entry = zip.getNextEntry()) != null;) {
                if (entry.getName().equals("pesajes-piloto.csv")) {
                    ByteArrayOutputStream content = new ByteArrayOutputStream();
                    byte[] buf = new byte[4096];
                    int read;
                    while ((read = zip.read(buf)) != -1) content.write(buf, 0, read);
                    String text = new String(content.toByteArray(), StandardCharsets.UTF_8);
                    require(text.contains(ranch) && text.contains("scale_kg") && text.split("\n").length == 6,
                            "CSV incompleto.");
                    csv++;
                } else {
                    require(entry.getName().startsWith("fotos/") && zip.read() == 255 && zip.read() == 216,
                            "JPEG inválido en el ZIP.");
                    photos++;
                }
                zip.closeEntry();
            }
        }
        require(photos == 5 && csv == 1, "Faltan fotografías o datos en el ZIP.");
    }

    private static void removeTestFiles(File path) throws IOException {
        if (!Files.isSymbolicLink(path.toPath()) && path.isDirectory()) {
            File[] children = path.listFiles();
            if (children == null) throw new IOException("No se pudo revisar el directorio de prueba.");
            for (File child : children) removeTestFiles(child);
        }
        Files.deleteIfExists(path.toPath());
    }

    private static void require(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
}
