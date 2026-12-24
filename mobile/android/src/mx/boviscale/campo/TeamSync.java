package mx.boviscale.campo;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.Mac;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import javax.net.ssl.HttpsURLConnection;

/** Un único destino. No se aceptan URL de invitación ni redirecciones. */
final class TeamSync {
    static final String ORIGIN = "https://boviscale-equipo-production.up.railway.app";
    private static final String ALIAS = "campo-equipo-v1";
    private static final String OFFLINE = "No se recibió confirmación. Se reintentará con conexión.";
    private static final String DENIED = "Acceso rechazado. Revisa el código con el administrador.";
    private static final ThreadPoolExecutor ACTIVITY = new ThreadPoolExecutor(1, 1, 0,
            TimeUnit.MILLISECONDS, new ArrayBlockingQueue<>(8), job -> {
                Thread thread = new Thread(job, "campo-actividad-en-vivo");
                thread.setDaemon(true);
                return thread;
            }, new ThreadPoolExecutor.DiscardOldestPolicy());

    private static final class Denied extends IOException {
        Denied() { super(DENIED); }
    }

    private static SecretKey key(boolean create) throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(ALIAS)) return (SecretKey) store.getKey(ALIAS, null);
        if (!create) throw new IOException();
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return generator.generateKey();
    }

    private static byte[] identity(String ranch, String group, String device) {
        return (ORIGIN + "/" + group + "/" + device + "/" + ranch.trim().toLowerCase(Locale.ROOT))
                .getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] encrypt(JSONObject secret, byte[] context) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key(true));
        cipher.updateAAD(context);
        byte[] encrypted = cipher.doFinal(secret.toString().getBytes(StandardCharsets.UTF_8));
        byte[] iv = cipher.getIV();
        if (iv.length != 12) throw new IOException();
        return ByteBuffer.allocate(iv.length + encrypted.length).put(iv).put(encrypted).array();
    }

    private static JSONObject decrypt(FieldStore.Team team) throws Exception {
        if (!ORIGIN.equals(team.origin)) throw new IOException();
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(false), new GCMParameterSpec(128, team.secret, 0, 12));
        cipher.updateAAD(identity(team.ranch, team.groupId, team.deviceId));
        return new JSONObject(new String(cipher.doFinal(team.secret, 12, team.secret.length - 12),
                StandardCharsets.UTF_8));
    }

    private static boolean internet(Context context, boolean wifiOnly) {
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        if (manager == null) return false;
        Network network = manager.getActiveNetwork();
        NetworkCapabilities caps = network == null ? null : manager.getNetworkCapabilities(network);
        return caps != null && caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                && caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
                && (!wifiOnly || caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI));
    }

    private static JSONObject post(String path, JSONObject body, JSONObject secret) throws Exception {
        HttpsURLConnection conn = (HttpsURLConnection) new URL(ORIGIN + path).openConnection();
        try {
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            conn.setConnectTimeout(9000);
            conn.setReadTimeout(15000);
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("Authorization", "Bearer " + secret.getString("code"));
            conn.setRequestProperty("X-Campo-Install", secret.getString("install"));
            byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
            conn.setFixedLengthStreamingMode(bytes.length);
            try (OutputStream out = conn.getOutputStream()) { out.write(bytes); }
            int status = conn.getResponseCode();
            if (status == 401 || status == 403) throw new Denied();
            if (status != 200) throw new IOException();
            try (InputStream in = conn.getInputStream()) {
                ByteArrayOutputStream data = new ByteArrayOutputStream();
                byte[] buf = new byte[512];
                int n;
                while ((n = in.read(buf)) != -1) {
                    if (data.size() + n > 4096) throw new IOException();
                    data.write(buf, 0, n);
                }
                return new JSONObject(data.toString("UTF-8"));
            }
        } finally {
            conn.disconnect();
        }
    }

    static void link(Context app, FieldStore store, String ranch, String input) throws IOException {
        String code = input.trim();
        if (!code.matches("BS1-[a-zA-Z0-9_-]{43}")) throw new IOException("Pega el código completo del teléfono.");
        if (store.team(ranch) != null) throw new IOException("Ya hay un equipo vinculado.");
        String group, device;
        byte[] sealed;
        try {
            SharedPreferences prefs = app.getSharedPreferences("campo", Context.MODE_PRIVATE);
            String install = prefs.getString("teamInstall", null);
            if (install == null) {
                install = UUID.randomUUID().toString();
                if (!prefs.edit().putString("teamInstall", install).commit()) throw new IOException();
            }
            JSONObject secret = new JSONObject().put("code", code).put("install", install);
            JSONObject info = post("/api/link", new JSONObject(), secret);
            group = UUID.fromString(info.getString("group_id")).toString();
            device = UUID.fromString(info.getString("device_id")).toString();
            if (!info.getString("salt").matches("[0-9a-f]{64}")) throw new IOException();
            sealed = encrypt(secret.put("salt", info.getString("salt")), identity(ranch, group, device));
        } catch (Denied error) {
            throw error;
        } catch (Exception error) {
            throw new IOException("No se pudo vincular. Revisa internet y vuelve a pegar el código.");
        }
        store.linkTeam(ranch, ORIGIN, sealed, group, device);
    }

    private static String animal(String salt, String tag) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(salt.getBytes(StandardCharsets.US_ASCII), "HmacSHA256"));
        byte[] raw = mac.doFinal(tag.trim().toLowerCase(Locale.ROOT).getBytes(StandardCharsets.UTF_8));
        StringBuilder value = new StringBuilder();
        for (byte b : raw) value.append(String.format(Locale.ROOT, "%02x", b & 255));
        return value.toString();
    }

    /** Envíos breves en segundo plano; los errores de red nunca detienen una estimación local. */
    static void activity(Context app, FieldStore.Team team, String session, String phase,
                         String tag, String day, double kg, double girth,
                         Double estimate, String model) {
        if (team == null || team.paused) return;
        try {
            ACTIVITY.execute(() -> {
                try {
                    if (!internet(app, true)) return;
                    try (FieldStore store = new FieldStore(app)) {
                        FieldStore.Team current = store.team(team.ranch);
                        if (current == null || current.paused || !team.deviceId.equals(current.deviceId)
                                || !team.groupId.equals(current.groupId)) return;
                        JSONObject secret = decrypt(current);
                        JSONObject payload = new JSONObject()
                                .put("session", session).put("phase", phase)
                                .put("animal", animal(secret.getString("salt"), tag))
                                .put("tag", current.shareTags ? tag : JSONObject.NULL)
                                .put("date", day)
                                .put("kg", kg == 0 ? JSONObject.NULL : kg)
                                .put("girth", girth == 0 ? JSONObject.NULL : girth)
                                .put("estimate", estimate == null ? JSONObject.NULL : estimate)
                                .put("model", model == null ? JSONObject.NULL : model);
                        post("/api/live", payload, secret);
                    }
                } catch (Exception ignored) {
                    // Las estimaciones locales y la cola de báscula funcionan sin telemetría.
                }
            });
        } catch (RuntimeException ignored) {
            // Una cola ocupada no interrumpe la captura.
        }
    }

    /** Al pausar, ocultar aretes o desvincular, pide retirar la última vista en vivo. */
    static void clearActivity(Context app, FieldStore.Team team, boolean hideTags) {
        if (team == null) return;
        try {
            ACTIVITY.execute(() -> {
                try {
                    if (!internet(app, false)) return;
                    JSONObject request = new JSONObject().put("clear", true).put("hide_tags", hideTags);
                    post("/api/live", request, decrypt(team));
                } catch (Exception ignored) {
                    // La vista caduca en el servidor aunque no llegue este aviso.
                }
            });
        } catch (RuntimeException ignored) {
            // La operación local no depende del panel.
        }
    }

    private static JSONObject body(FieldStore.Event e, JSONObject secret) throws Exception {
        JSONObject data = new JSONObject().put("uuid", e.uuid).put("revision", e.revision).put("op", e.op);
        if ("upsert".equals(e.op)) {
            if (e.shareTags) data.put("tag", e.tag);
            data.put("animal", animal(secret.getString("salt"), e.tag)).put("date", e.date)
                    .put("kg", e.kg).put("girth", e.girth == 0 ? JSONObject.NULL : e.girth)
                    .put("encoder", "mobilenet-v1")
                    .put("v1", Base64.encodeToString(e.vector1, Base64.NO_WRAP))
                    .put("v2", e.vector2 == null ? JSONObject.NULL : Base64.encodeToString(e.vector2, Base64.NO_WRAP));
        }
        return data;
    }

    /** Un límite por tanda evita ocupar el teléfono indefinidamente al recuperar la red. */
    static synchronized boolean drain(Context context) {
        try (FieldStore store = new FieldStore(context)) {
            for (FieldStore.Team team : store.activeTeams()) {
                if (team.pending == 0) continue;
                try {
                    JSONObject secret = decrypt(team);
                    for (int i = 0; i < 40; i++) {
                        if (Thread.currentThread().isInterrupted()) return true;
                        FieldStore.Event event = store.nextEvent(team);
                        if (event == null) break;
                        JSONObject payload = body(event, secret);
                        if (!store.isActive(team)) break;
                        JSONObject ack = post("/api/events", payload, secret);
                        if (!event.uuid.equals(ack.getString("uuid")) || event.revision != ack.getInt("revision"))
                            throw new IOException();
                        store.acknowledge(team, event);
                    }
                } catch (Exception error) {
                    store.syncError(team, error instanceof Denied ? DENIED : OFFLINE);
                }
            }
            for (FieldStore.Team t : store.activeTeams()) if (t.pending > 0) return true;
            return false;
        }
    }
}
