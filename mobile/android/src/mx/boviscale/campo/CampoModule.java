package mx.boviscale.campo;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.provider.MediaStore;

import com.facebook.react.bridge.Arguments;
import com.facebook.react.bridge.BaseActivityEventListener;
import com.facebook.react.bridge.Promise;
import com.facebook.react.bridge.ReactApplicationContext;
import com.facebook.react.bridge.ReactContextBaseJavaModule;
import com.facebook.react.bridge.ReactMethod;
import com.facebook.react.bridge.WritableArray;
import com.facebook.react.bridge.WritableMap;

import java.io.File;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;

/** Puente local. SQLite, imágenes, inferencia y entrenamiento comparten una única cola. */
public final class CampoModule extends ReactContextBaseJavaModule {
    private static final int CAMERA = 27101, GALLERY = 27102, EXPORT = 27103;
    private static final Object WAITING = new Object();
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final ReactApplicationContext app;
    private final FieldStore store;
    private final SharedPreferences prefs;
    private Vision vision;
    private volatile boolean closed;
    private volatile Request pending;

    public CampoModule(ReactApplicationContext context) {
        super(context);
        app = context;
        store = new FieldStore(context);
        prefs = context.getSharedPreferences("campo", Context.MODE_PRIVATE);
        app.addActivityEventListener(listener);
        worker.execute(() -> {
            Photos.purge(app);
            TeamJob.schedule(app, store, false);
        });
    }

    @Override public String getName() { return "Campo"; }

    private interface Job { Object run() throws Exception; }

    private void complete(Promise promise, Job job) {
        try {
            Object value = job.run();
            if (value != WAITING && !closed) promise.resolve(value);
        } catch (Exception | LinkageError | OutOfMemoryError error) {
            if (closed) return;
            String message = "No se completó la operación. Revisa los datos y el espacio disponible.";
            if (error instanceof OutOfMemoryError) message = "Falta memoria. Prueba con una imagen más pequeña.";
            else if (error instanceof LinkageError) message = "El teléfono no pudo cargar el modelo visual.";
            else if (error instanceof SecurityException) message = "No hay acceso al archivo seleccionado.";
            else if ((error instanceof IllegalArgumentException || error instanceof IOException)
                    && error.getMessage() != null) message = error.getMessage();
            promise.reject("E_CAMPO", message);
        }
    }

    private void submit(Promise promise, Job job) {
        try {
            worker.execute(() -> {
                if (closed) return;
                if (pending != null) promise.reject("E_OCUPADO", "Finaliza la selección de archivo o la captura.");
                else complete(promise, job);
            });
        } catch (RejectedExecutionException error) {
            promise.reject("E_CERRADO", "Se cerró la aplicación.");
        }
    }

    private static String text(String value, String field) {
        String clean = value == null ? "" : value.trim();
        if (clean.isEmpty() || clean.length() > 80 || clean.chars().anyMatch(Character::isISOControl)) {
            throw new IllegalArgumentException("Revisa " + field + ". Usa entre 1 y 80 caracteres.");
        }
        return clean;
    }

    private static String key(String value) {
        return value.trim().toLowerCase(Locale.ROOT);
    }

    private String current() {
        String selected = prefs.getString("ranch", "");
        if (!selected.isEmpty()) return selected;
        List<String> names = store.ranches();
        return names.isEmpty() ? "" : names.get(0);
    }

    private List<String> ranchNames(String selected) {
        // Conservar también los ranchos recién creados que todavía no tienen capturas.
        LinkedHashMap<String, String> names = new LinkedHashMap<>();
        if (!selected.isEmpty()) names.put(key(selected), selected);
        for (String name : store.ranches()) names.putIfAbsent(key(name), name);
        for (String name : prefs.getStringSet("ranches", Collections.emptySet())) {
            names.putIfAbsent(key(name), name);
        }
        return new ArrayList<>(names.values());
    }

    private String active(String expected) {
        String selected = current();
        if (selected.isEmpty()) throw new IllegalArgumentException("Selecciona primero un rancho.");
        if (expected != null && !key(selected).equals(key(expected))) {
            throw new IllegalArgumentException("El rancho activo ha cambiado. Vuelve a seleccionarlo.");
        }
        return selected;
    }

    private File modelFile(String ranch) {
        UUID id = UUID.nameUUIDFromBytes(key(ranch).getBytes(StandardCharsets.UTF_8));
        return new File(app.getFilesDir(), "ajuste-" + id + ".bin");
    }

    private File draft(int slot) {
        if (slot != 0 && slot != 1) throw new IllegalArgumentException("Selecciona uno de los dos costados.");
        return new File(app.getFilesDir(), "borrador-" + slot + ".jpg");
    }

    private void clearDraft() throws IOException {
        Files.deleteIfExists(draft(0).toPath());
        Files.deleteIfExists(draft(1).toPath());
    }

    private String draftUri(int slot) {
        File file = draft(slot);
        if (!file.isFile()) return null;
        // El nombre de trabajo es estable. Cambiar la clave de caché de Image al reemplazar la foto.
        return Uri.fromFile(file).buildUpon().appendQueryParameter("v", Long.toString(file.lastModified()))
                .build().toString();
    }

    private static WritableMap metrics(Trainer.Metrics value) {
        WritableMap result = Arguments.createMap();
        result.putInt("n", value.n);
        result.putInt("hits", value.hits);
        result.putDouble("maeKg", value.maeKg);
        result.putDouble("percent", value.percent);
        return result;
    }

    private static WritableMap summary(Trainer.Model model) {
        WritableMap result = Arguments.createMap();
        result.putInt("n", model.n);
        result.putInt("girthN", model.girthN);
        result.putMap("photos", metrics(model.photos));
        if (model.tape == null) result.putNull("tape");
        else result.putMap("tape", metrics(model.tape));
        return result;
    }

    private static WritableMap entry(FieldStore.Entry e) {
        WritableMap item = Arguments.createMap();
        item.putDouble("id", e.id);
        item.putString("tag", e.tag);
        item.putString("date", e.date);
        item.putString("model", e.model);
        item.putDouble("kg", e.kg);
        item.putDouble("girth", e.girth);
        item.putDouble("estimated", e.estimated);
        item.putString("first", Uri.fromFile(e.first).toString());
        item.putString("second", e.second == null ? null : Uri.fromFile(e.second).toString());
        return item;
    }

    @ReactMethod public void teamStatus(String ranch, Promise promise) {
        submit(promise, () -> {
            FieldStore.Team team = store.team(active(ranch));
            WritableMap status = Arguments.createMap();
            status.putBoolean("linked", team != null);
            if (team != null) {
                status.putBoolean("shareTags", team.shareTags);
                status.putBoolean("paused", team.paused);
                status.putInt("pending", team.pending);
                status.putDouble("lastSuccess", team.lastSuccess);
                status.putString("error", team.error);
                status.putString("group", team.groupId.substring(0, 8));
            }
            return status;
        });
    }

    @ReactMethod public void linkTeam(String ranch, String code, Promise promise) {
        submit(promise, () -> {
            TeamSync.link(app, store, active(ranch), code);
            TeamJob.schedule(app, store, false);
            return null;
        });
    }

    @ReactMethod public void manageTeam(String ranch, String action, Promise promise) {
        submit(promise, () -> {
            String name = active(ranch);
            FieldStore.Team previous = store.team(name);
            switch (action) {
                case "pause": store.pauseTeam(name, true); break;
                case "resume": store.pauseTeam(name, false); break;
                case "unlink": store.unlinkTeam(name); break;
                case "share": store.shareTags(name, true); break;
                case "hide": store.shareTags(name, false); break;
                case "send": break;
                default: throw new IllegalArgumentException("Acción no disponible.");
            }
            if (action.equals("pause") || action.equals("unlink") || action.equals("hide")) {
                TeamSync.clearActivity(app, previous, action.equals("hide"));
            }
            if (!TeamJob.schedule(app, store, action.equals("send")) && action.equals("send")) {
                throw new IOException("Android no pudo programar el envío. Conservamos tus pendientes.");
            }
            return null;
        });
    }

    @ReactMethod public void state(String ranch, Promise promise) {
        submit(promise, () -> {
            String selected = current();
            String name = ranch == null || ranch.trim().isEmpty() ? selected : text(ranch, "el rancho");
            WritableArray names = Arguments.createArray();
            for (String existing : ranchNames(selected)) {
                names.pushString(existing);
                if (key(existing).equals(key(name))) name = existing;
            }
            WritableArray entries = Arguments.createArray();
            if (!name.isEmpty()) for (FieldStore.Entry e : store.entries(name)) entries.pushMap(entry(e));
            WritableArray images = Arguments.createArray();
            for (int i = 0; i < 2; i++) {
                images.pushString(!selected.isEmpty() && key(selected).equals(key(name)) ? draftUri(i) : null);
            }
            WritableMap out = Arguments.createMap();
            out.putString("ranch", name);
            out.putArray("ranches", names);
            out.putArray("entries", entries);
            out.putArray("draft", images);
            out.putInt("count", name.isEmpty() ? 0 : store.samples(name).size());
            File file = modelFile(name);
            // Un ajuste ilegible no debe impedir exportar el historial ni abrir otro rancho.
            if (!name.isEmpty() && file.isFile()) {
                try {
                    out.putMap("model", summary(Trainer.load(file)));
                } catch (IOException error) {
                    out.putNull("model");
                    out.putBoolean("modelError", true);
                }
            } else out.putNull("model");
            return out;
        });
    }

    @ReactMethod public void selectRanch(String name, Promise promise) {
        submit(promise, () -> {
            String value = text(name, "el nombre del rancho");
            String old = current();
            if (key(value).equals(key(old))) return old;
            List<String> names = ranchNames(old);
            for (String existing : names) {
                if (key(value).equals(key(existing))) value = existing;
            }
            names.add(value);
            clearDraft();
            if (!prefs.edit().putString("ranch", value).putStringSet("ranches", new HashSet<>(names)).commit()) {
                throw new IOException("No se pudo guardar la selección del rancho.");
            }
            return value;
        });
    }

    @ReactMethod public void clearPhoto(int slot, Promise promise) {
        submit(promise, () -> {
            Files.deleteIfExists(draft(slot).toPath());
            return null;
        });
    }

    @ReactMethod public void save(String ranch, String tag, double kg, double girth, Promise promise) {
        submit(promise, () -> {
            String name = active(ranch);
            String animal = text(tag, "el arete");
            if (kg != 0 && !(kg >= 40 && kg <= 1300)) throw new IllegalArgumentException("Usa un peso de 40 a 1300 kg.");
            if (girth != 0 && !(girth >= 70 && girth <= 300)) throw new IllegalArgumentException("Usa un perímetro de 70 a 300 cm.");
            File left = draft(0), right = draft(1);
            if (!left.isFile() && !right.isFile()) throw new IllegalArgumentException("Agrega al menos una foto.");
            File first = left.isFile() ? left : right;
            File second = left.isFile() && right.isFile() ? right : null;
            String day = LocalDate.now().toString();
            String session = UUID.randomUUID().toString();
            FieldStore.Team linked = store.team(name);
            TeamSync.activity(app, linked, session, "estimating", animal, day, kg, girth, null, null);
            try {
                if (vision == null) vision = new Vision(app);
                float[] a = vision.encode(first), b = second == null ? null : vision.encode(second);
                if (b != null && Arrays.equals(a, b)) throw new IllegalArgumentException("Las dos vistas son idénticas.");
                File file = modelFile(name);
                Trainer.Model local = file.isFile() ? Trainer.load(file) : null;
                boolean trained = local != null && (girth == 0 || local.girthN >= Trainer.MIN);
                boolean seen = trained && local.contains(animal);
                String label = girth > 0 ? (trained ? "Cinta local" : "Cinta general")
                        : (trained ? "Fotos locales" : "Fotos V1");
                if (seen) label += " · ya entrenado";
                double estimate = trained ? local.predict(a, b, girth)
                        : girth > 0 ? Trainer.tapeBaseline(girth) : vision.predict(a, b);
                store.add(name, animal, day, kg, girth, estimate, label, first, second, a, b);
                TeamJob.schedule(app, store, false);
                clearDraft();
                TeamSync.activity(app, linked, session, "complete", animal, day, kg, girth, estimate, label);
                WritableMap result = Arguments.createMap();
                result.putDouble("estimated", estimate);
                result.putString("model", label);
                result.putBoolean("seen", seen);
                return result;
            } catch (Exception | LinkageError | OutOfMemoryError failure) {
                TeamSync.activity(app, linked, session, "failed", animal, day, kg, girth, null, null);
                throw failure;
            }
        });
    }

    @ReactMethod public void train(String ranch, Promise promise) {
        submit(promise, () -> {
            String name = active(ranch);
            Trainer.fit(store.samples(name)).save(modelFile(name));
            return null;
        });
    }

    @ReactMethod public void resetModel(String ranch, Promise promise) {
        submit(promise, () -> {
            Files.deleteIfExists(modelFile(active(ranch)).toPath());
            return null;
        });
    }

    private long ownedId(String name, double id) {
        for (FieldStore.Entry row : store.entries(name)) {
            if (row.id == id) return row.id;
        }
        throw new IllegalArgumentException("No se encontró esa captura en el rancho seleccionado.");
    }

    @ReactMethod public void weigh(double id, double kg, Promise promise) {
        submit(promise, () -> {
            store.weigh(ownedId(active(null), id), kg);
            TeamJob.schedule(app, store, false);
            return null;
        });
    }

    @ReactMethod public void remove(String ranch, double id, Promise promise) {
        submit(promise, () -> {
            String name = active(ranch);
            long owned = ownedId(name, id);
            Files.deleteIfExists(modelFile(name).toPath());
            store.remove(owned);
            TeamJob.schedule(app, store, false);
            return null;
        });
    }

    private static final class Request {
        final int code, slot;
        final String ranch;
        final Uri capture;
        final Promise promise;

        Request(int code, int slot, String ranch, Uri capture, Promise promise) {
            this.code = code;
            this.slot = slot;
            this.ranch = ranch;
            this.capture = capture;
            this.promise = promise;
        }
    }

    @ReactMethod public void pick(int slot, boolean camera, Promise promise) {
        submit(promise, () -> {
            String ranch = active(null);
            draft(slot); // Verificar el índice antes de conceder acceso a la cámara.
            Intent intent = camera ? Photos.camera(app) : Photos.gallery();
            Uri capture = camera ? intent.getParcelableExtra(MediaStore.EXTRA_OUTPUT) : null;
            return launch(intent, new Request(camera ? CAMERA : GALLERY, slot, ranch, capture, promise));
        });
    }

    @ReactMethod public void exportZip(String ranch, Promise promise) {
        submit(promise, () -> {
            String name = active(ranch);
            if (store.entries(name).isEmpty()) throw new IllegalArgumentException("El rancho aún no tiene capturas.");
            Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE).setType("application/zip")
                    .putExtra(Intent.EXTRA_TITLE, "BoviScale-" + LocalDate.now() + ".zip");
            return launch(intent, new Request(EXPORT, -1, name, null, promise));
        });
    }

    private Object launch(Intent intent, Request request) {
        pending = request;
        app.runOnUiQueueThread(() -> {
            if (closed || pending != request) return;
            Activity activity = app.getCurrentActivity();
            if (activity != null && !activity.isFinishing() && !activity.isDestroyed()) {
                try {
                    activity.startActivityForResult(intent, request.code);
                    return;
                } catch (RuntimeException ignored) {
                    // El dispositivo puede no incluir cámara o selector de archivos.
                }
            }
            finish(request, () -> { throw new IOException("No se pudo abrir la cámara o el selector de archivos."); });
        });
        return WAITING;
    }

    private final BaseActivityEventListener listener = new BaseActivityEventListener() {
        @Override public void onActivityResult(Activity activity, int code, int result, Intent data) {
            Request request = pending;
            if (request == null || request.code != code) return;
            Uri uri = request.capture != null ? request.capture : data == null ? null : data.getData();
            finish(request, () -> {
                if (result != Activity.RESULT_OK || uri == null) return code == EXPORT ? Boolean.FALSE : null;
                active(request.ranch);
                if (!"content".equals(uri.getScheme())) throw new IOException("Ubicación no admitida.");
                if (code == EXPORT) {
                    try (OutputStream stream = app.getContentResolver().openOutputStream(uri, "wt")) {
                        if (stream == null) throw new IOException("No se pudo abrir el destino del ZIP.");
                        store.export(request.ranch, stream);
                    }
                    return true;
                }
                Photos.prepare(app, uri, draft(request.slot));
                return draftUri(request.slot);
            });
        }
    };

    private void finish(Request request, Job job) {
        if (closed) return;
        try {
            worker.execute(() -> {
                if (closed || request != pending) return;
                pending = null;
                try {
                    complete(request.promise, job);
                } finally {
                    Photos.discardCapture(app, request.capture);
                }
            });
        } catch (RejectedExecutionException ignored) {
            // invalidate ya ha encolado el cierre y la retirada de permisos.
        }
    }

    @Override public synchronized void invalidate() {
        if (closed) return;
        closed = true;
        app.removeActivityEventListener(listener);
        worker.execute(() -> {
            if (pending != null) Photos.discardCapture(app, pending.capture);
            pending = null;
            store.close();
            if (vision != null) try { vision.close(); } catch (Exception ignored) {}
        });
        worker.shutdown();
        super.invalidate();
    }
}
