package mx.boviscale.campo;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/** Regresión del rancho. Una fila por bovino, incluso si hay dos vistas. */
public final class Trainer {
    public static final int FEATURES = 1280;
    public static final int MIN = 5, MAX = 200;
    private static final int MAGIC = 0x42565431; // BVT1
    private static final double RIDGE = .08;
    // Control de cinta de V4, ajustado con 199 animales de desarrollo.
    // exp(media(log(kg) - 1.8 * log(cm))). Intervalo observado de 153 a 230 cm.
    private static final double GIRTH_SCALE = .03817763771164048;

    private Trainer() {}

    public static final class Sample {
        private final String id;
        private final float[] first, second;
        private final double kg, girth;

        /** second puede ser null. girthCm=0 significa sin medición. */
        public Sample(String animalId, float[] first, float[] second, double kg, double girthCm) {
            id = canonical(animalId);
            if (id.isEmpty()) throw new IllegalArgumentException("Se necesita el arete de cada bovino.");
            if (!(kg >= 40 && kg <= 1300)) throw new IllegalArgumentException("Usa pesos de báscula entre 40 y 1300 kg.");
            if (girthCm != 0) checkGirth(girthCm);
            this.first = checkedCopy(first);
            this.second = second == null ? null : checkedCopy(second);
            this.kg = kg;
            this.girth = girthCm;
        }
    }

    public static final class Metrics {
        public final int n, hits;
        public final double maeKg, percent;

        private Metrics(int n, int hits, double maeKg) {
            this.n = n;
            this.hits = hits;
            this.maeKg = maeKg;
            percent = 100. * hits / n;
        }
    }

    public static final class Model {
        public final int n, girthN;
        public final Metrics photos, tape;
        private final String[] ids;
        private final float[][] support;
        private final double[] dual;
        private final double intercept, tapeOffset;

        private Model(String[] ids, float[][] support, double[] dual, double intercept,
                      int girthN, double tapeOffset, Metrics photos, Metrics tape) {
            this.ids = ids;
            this.n = ids.length;
            this.support = support;
            this.dual = dual;
            this.intercept = intercept;
            this.girthN = girthN;
            this.tapeOffset = tapeOffset;
            this.photos = photos;
            this.tape = tape;
        }

        public boolean contains(String animalId) {
            String id = canonical(animalId);
            for (String seen : ids) if (seen.equals(id)) return true;
            return false;
        }

        /** Con cinta, usa exclusivamente el perímetro. El ajuste local requiere cinco medidas. */
        public double predict(float[] first, float[] second, double girthCm) {
            if (girthCm != 0) return roundedKg(Math.exp(logTape(girthCm) + tapeOffset));
            float[] query = join(first, second);
            double logKg = intercept;
            for (int i = 0; i < n; i++) logKg += dual[i] * kernel(query, support[i]);
            return roundedKg(Math.exp(logKg));
        }

        /** Sustituye el ajuste anterior solo después de escribir el nuevo por completo. */
        public void save(File file) throws IOException {
            File parent = file.getAbsoluteFile().getParentFile();
            Files.createDirectories(parent.toPath());
            File temp = File.createTempFile("model-", ".tmp", parent);
            try {
                try (DataOutputStream out = new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(temp.toPath())))) {
                    out.writeInt(MAGIC);
                    out.writeInt(n);
                    out.writeInt(girthN);
                    out.writeDouble(intercept);
                    out.writeDouble(tapeOffset);
                    out.writeInt(photos.hits);
                    out.writeDouble(photos.maeKg);
                    if (tape != null) {
                        out.writeInt(tape.hits);
                        out.writeDouble(tape.maeKg);
                    }
                    for (int i = 0; i < n; i++) {
                        out.writeUTF(ids[i]);
                        out.writeDouble(dual[i]);
                        out.write(pack(support[i]));
                    }
                }
                Files.move(temp.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            } finally {
                Files.deleteIfExists(temp.toPath());
            }
        }
    }

    public static Model load(File file) throws IOException {
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(Files.newInputStream(file.toPath())))) {
            if (in.readInt() != MAGIC) throw new IOException("Versión de entrenamiento desconocida.");
            int n = in.readInt(), girthN = in.readInt();
            if (n < MIN || n > MAX || girthN < 0 || girthN > n) throw new IOException("Ajuste dañado.");
            double intercept = finite(in), offset = finite(in);
            Metrics photos = readMetrics(in, n), tape = girthN >= MIN ? readMetrics(in, girthN) : null;
            String[] ids = new String[n];
            float[][] support = new float[n][];
            double[] dual = new double[n];
            byte[] buffer = new byte[FEATURES * 4];
            for (int i = 0; i < n; i++) {
                ids[i] = in.readUTF();
                dual[i] = finite(in);
                in.readFully(buffer);
                support[i] = unpack(buffer);
            }
            if (in.read() != -1) throw new IOException("Formato de entrenamiento dañado.");
            return new Model(ids, support, dual, intercept, girthN, offset, photos, tape);
        } catch (IllegalArgumentException e) {
            throw new IOException("Ajuste dañado.", e);
        }
    }

    private static double finite(DataInputStream in) throws IOException {
        double x = in.readDouble();
        if (!Double.isFinite(x)) throw new IOException("Ajuste dañado.");
        return x;
    }

    private static Metrics readMetrics(DataInputStream in, int n) throws IOException {
        int hits = in.readInt();
        double mae = finite(in);
        if (hits < 0 || hits > n || mae < 0) throw new IOException("Métricas dañadas.");
        return new Metrics(n, hits, mae);
    }

    public static byte[] pack(float[] vector) {
        if (vector == null) return null;
        check(vector);
        ByteBuffer bytes = ByteBuffer.allocate(FEATURES * 4);
        bytes.asFloatBuffer().put(vector);
        return bytes.array();
    }

    public static float[] unpack(byte[] bytes) {
        if (bytes == null) return null;
        if (bytes.length != FEATURES * 4) throw new IllegalArgumentException("Datos de foto incompletos.");
        float[] vector = new float[FEATURES];
        ByteBuffer.wrap(bytes).asFloatBuffer().get(vector);
        check(vector);
        return vector;
    }

    private static String canonical(String id) {
        return id == null ? "" : id.trim().toLowerCase(Locale.ROOT);
    }

    private static double check(float[] vector) {
        if (vector == null || vector.length != FEATURES) throw new IllegalArgumentException("Falta una foto válida.");
        double squared = 0;
        for (float v : vector) squared += (double) v * v;
        if (!Double.isFinite(squared) || squared == 0) throw new IllegalArgumentException("No se pudo procesar la foto.");
        return Math.sqrt(squared);
    }

    static void normalize(float[] vector) {
        double norm = check(vector);
        for (int i = 0; i < vector.length; i++) vector[i] /= norm;
    }

    private static float[] checkedCopy(float[] features) {
        check(features);
        return features.clone();
    }

    private static float[] join(float[] first, float[] second) {
        float[] mean = checkedCopy(first);
        normalize(mean);
        if (second != null) {
            double divisor = check(second);
            for (int i = 0; i < FEATURES; i++) mean[i] += second[i] / divisor;
            normalize(mean);
        }
        return mean;
    }

    private static double kernel(float[] a, float[] b) {
        double dot = 0;
        for (int i = 0; i < FEATURES; i++) dot += (double) a[i] * b[i];
        return dot * dot;
    }

    private static double roundedKg(double kg) {
        return Math.rint(Math.max(40., Math.min(1300., kg)) * 10.) / 10.;
    }

    private static void checkGirth(double cm) {
        if (!(cm >= 70 && cm <= 300)) throw new IllegalArgumentException("Usa un perímetro entre 70 y 300 cm.");
    }

    private static double logTape(double cm) {
        checkGirth(cm);
        return Math.log(GIRTH_SCALE) + 1.8 * Math.log(cm);
    }

    public static double tapeBaseline(double cm) {
        return roundedKg(Math.exp(logTape(cm)));
    }

    private static double medianExcept(double[] values, int n, int omit) {
        double[] sorted = new double[omit < 0 ? n : n - 1];
        int p = 0;
        for (int i = 0; i < n; i++) if (i != omit) sorted[p++] = values[i];
        Arrays.sort(sorted);
        return .5 * (sorted[(p - 1) / 2] + sorted[p / 2]);
    }

    /** El llamante separa los ranchos antes de ajustar. Ningún arete puede aparecer dos veces. */
    public static Model fit(List<Sample> samples) {
        int n = samples.size();
        if (n < MIN || n > MAX) throw new IllegalArgumentException("Elige entre 5 y 200 bovinos de un solo rancho.");
        String[] ids = new String[n];
        Set<String> distinct = new HashSet<>();
        Set<java.nio.FloatBuffer> seen = new HashSet<>();
        float[][] support = new float[n][];
        double[] target = new double[n], tapeResidual = new double[n];
        int girthN = 0;
        for (int i = 0; i < n; i++) {
            Sample sample = samples.get(i);
            ids[i] = sample.id;
            if (!distinct.add(ids[i])) throw new IllegalArgumentException("Hay aretes repetidos en el ajuste.");
            if (!seen.add(java.nio.FloatBuffer.wrap(sample.first)) ||
                    (sample.second != null && !seen.add(java.nio.FloatBuffer.wrap(sample.second)))) {
                throw new IllegalArgumentException("Hay fotos idénticas en el ajuste. Revisa los registros.");
            }
            target[i] = Math.log(sample.kg);
            support[i] = join(sample.first, sample.second);
            if (sample.girth != 0) tapeResidual[girthN++] = target[i] - logTape(sample.girth);
        }

        // A = K + lambda I. Se factoriza una sola vez mediante Cholesky.
        double[][] l = new double[n][n];
        for (int i = 0; i < n; i++) {
            for (int j = 0; j <= i; j++) {
                double a = kernel(support[i], support[j]);
                for (int k = 0; k < j; k++) a -= l[i][k] * l[j][k];
                l[i][j] = i == j ? Math.sqrt(a + RIDGE) : a / l[j][j];
            }
        }
        double[] dual = solve(l, target);
        double[] ones = new double[n];
        Arrays.fill(ones, 1.);
        double[] v = solve(l, ones);
        double sum = 0., total = 0.;
        for (int i = 0; i < n; i++) {
            sum += dual[i];
            total += v[i];
        }
        double intercept = sum / total;
        int hits = 0, tapeHits = 0, ti = 0;
        double errorSum = 0., tapeSum = 0.;
        for (int i = 0; i < n; i++) {
            Sample row = samples.get(i);
            dual[i] -= intercept * v[i];
            // Dejar un animal fuera equivale a y_i - dual_i / P_ii, donde
            // P = A^-1 - vv'/sum(v) elimina el intercepto sin penalizar.
            double[] unit = new double[n];
            unit[i] = 1.;
            double diagonal = solve(l, unit)[i] - v[i] * v[i] / total;
            double pred = roundedKg(Math.exp(target[i] - dual[i] / diagonal));
            double error = Math.abs(pred - row.kg);
            if (error <= .1 * row.kg + 1e-9) hits++;
            errorSum += error;
            if (girthN >= MIN && row.girth != 0) {
                double localOffset = medianExcept(tapeResidual, girthN, ti++);
                double tape = roundedKg(Math.exp(logTape(row.girth) + localOffset));
                double tapeError = Math.abs(tape - row.kg);
                if (tapeError <= .1 * row.kg + 1e-9) tapeHits++;
                tapeSum += tapeError;
            }
        }
        Metrics photos = new Metrics(n, hits, errorSum / n);
        Metrics tape = girthN >= MIN ? new Metrics(girthN, tapeHits, tapeSum / girthN) : null;
        double tapeOffset = girthN >= MIN ? medianExcept(tapeResidual, girthN, -1) : 0.;
        return new Model(ids, support, dual, intercept, girthN, tapeOffset, photos, tape);
    }

    /** Sustituciones triangular inferior y superior para resolver LL'x = rhs. */
    private static double[] solve(double[][] l, double[] rhs) {
        double[] x = rhs.clone();
        for (int i = 0; i < x.length; i++) {
            for (int j = 0; j < i; j++) x[i] -= l[i][j] * x[j];
            x[i] /= l[i][i];
        }
        for (int i = x.length - 1; i >= 0; i--) {
            for (int j = i + 1; j < x.length; j++) x[i] -= l[j][i] * x[j];
            x[i] /= l[i][i];
        }
        return x;
    }
}
