package mx.boviscale.campo;

import android.content.Context;
import android.content.res.AssetManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtSession;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.FloatBuffer;
import java.util.Arrays;
import java.util.Collections;

/** MobileNetV2 y regresor de field-bandas-v1 para predicción sin conexión. */
public final class Vision implements AutoCloseable {
    private static final int SIZE = 224;
    private static final float[] MEAN = {.485f, .456f, .406f};
    private static final float[] STD = {.229f, .224f, .225f};
    private final double[] weights = new double[Trainer.FEATURES];
    private final double bias, minKg, maxKg;
    private final OrtEnvironment environment;
    private final OrtSession.SessionOptions options;
    private final OrtSession session;
    private final String inputName;
    private boolean closed;

    public Vision(Context context) throws IOException, OrtException {
        AssetManager assets = context.getAssets();
        try (DataInputStream stream = new DataInputStream(new BufferedInputStream(assets.open("regressor.bin")))) {
            if (stream.readInt() != 0x424f5631) throw new IOException("El regresor móvil no corresponde a V1.");
            for (int i = 0; i < weights.length; i++) weights[i] = stream.readDouble();
            bias = stream.readDouble();
            minKg = stream.readDouble();
            maxKg = stream.readDouble();
        }
        byte[] bytes;
        try (InputStream stream = assets.open("encoder.onnx")) {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream(stream.available());
            byte[] block = new byte[65536];
            int count;
            while ((count = stream.read(block)) != -1) buffer.write(block, 0, count);
            bytes = buffer.toByteArray();
        }
        environment = OrtEnvironment.getEnvironment();
        options = new OrtSession.SessionOptions();
        try {
            options.setIntraOpNumThreads(2);
            session = environment.createSession(bytes, options);
        } catch (OrtException | RuntimeException e) {
            options.close();
            throw e;
        }
        inputName = session.getInputNames().iterator().next();
    }

    /** Las fotos del piloto ya están orientadas y tienen como máximo 1600 px por lado. */
    public synchronized float[] encode(File jpeg) throws IOException, OrtException {
        if (closed) throw new IOException("La sesión del modelo ya terminó.");
        Bitmap image = BitmapFactory.decodeFile(jpeg.getAbsolutePath());
        if (image == null) throw new IOException("No se pudo abrir la fotografía.");
        int width = image.getWidth(), height = image.getHeight();
        int[] rgb;
        try {
            rgb = new int[width * height];
            image.getPixels(rgb, 0, width, 0, 0, width, height);
        } finally {
            image.recycle();
        }
        FloatBuffer input = FloatBuffer.wrap(preprocess(rgb, width, height));
        try (OnnxTensor tensor = OnnxTensor.createTensor(environment, input, new long[]{1, 3, SIZE, SIZE});
             OrtSession.Result outputs = session.run(Collections.singletonMap(inputName, tensor))) {
            FloatBuffer vector = ((OnnxTensor) outputs.get(0)).getFloatBuffer();
            if (vector == null || vector.remaining() != weights.length) {
                throw new IOException("La salida de MobileNet tiene dimensiones incompatibles.");
            }
            float[] features = new float[weights.length];
            vector.get(features);
            Trainer.normalize(features);
            return features;
        }
    }

    // Filtro triangular separable, ampliado al reducir la foto. El bilineal
    // sencillo de Bitmap.createScaledBitmap perdería detalle al submuestrear.
    private static void resizeAxis(int[] src, int srcLength, int srcStride,
                                   int[] dst, int dstLength, int dstStride, int lines) {
        double scale = (double) srcLength / dstLength;
        double radius = Math.max(1, scale);
        double inverse = 1. / radius;
        int[] taps = new int[2 * (int) Math.ceil(radius) + 2];
        for (int i = 0; i < dstLength; i++) {
            double center = (i + .5) * scale - .5;
            int start = Math.max(0, (int) Math.ceil(center - radius));
            int end = Math.min(srcLength, (int) Math.floor(center + radius) + 1);
            double total = 0;
            for (int j = start; j < end; j++) total += 1. - Math.abs(j - center) * inverse;
            for (int j = start; j < end; j++) {
                taps[j - start] = (int) Math.round((1 << 22) * (1. - Math.abs(j - center) * inverse) / total);
            }
            for (int line = 0; line < lines; line++) {
                int offset = srcStride == 1 ? line * srcLength : line;
                int r = 1 << 21, g = r, b = r;
                for (int j = start; j < end; j++) {
                    int color = src[offset + j * srcStride], tap = taps[j - start];
                    r += ((color >> 16) & 255) * tap;
                    g += ((color >> 8) & 255) * tap;
                    b += (color & 255) * tap;
                }
                int index = (dstStride == 1 ? line * dstLength : line) + i * dstStride;
                dst[index] = ((r >> 22) << 16) | ((g >> 22) << 8) | (b >> 22);
            }
        }
    }

    static float[] preprocess(int[] rgb, int w, int h) {
        int max = Math.max(w, h);
        int outW = Math.max(1, (int) Math.rint((double) w / max * SIZE));
        int outH = Math.max(1, (int) Math.rint((double) h / max * SIZE));
        int[] horizontal = new int[outW * h];
        int[] resized = new int[outW * outH];
        resizeAxis(rgb, w, 1, horizontal, outW, 1, h);
        resizeAxis(horizontal, h, outW, resized, outH, outW, outW);
        int left = (int) Math.rint((SIZE - outW) / 2.0);
        int top = (int) Math.rint((SIZE - outH) / 2.0);
        int[] padded = new int[SIZE * SIZE];
        Arrays.fill(padded, 0x7c7468);
        for (int y = 0; y < outH; y++) {
            System.arraycopy(resized, y * outW, padded, (y + top) * SIZE + left, outW);
        }
        float[] tensor = new float[padded.length * 3];
        for (int c = 0; c < 3; c++) {
            for (int i = 0; i < padded.length; i++) {
                int sample = (padded[i] >> (16 - 8 * c)) & 255;
                tensor[c * padded.length + i] = (sample / 255f - MEAN[c]) / STD[c];
            }
        }
        return tensor;
    }

    private double single(float[] features) {
        if (features == null || features.length != weights.length) throw new IllegalArgumentException("Falta la foto.");
        double logWeight = bias;
        for (int i = 0; i < weights.length; i++) logWeight += weights[i] * features[i];
        if (!Double.isFinite(logWeight)) throw new IllegalArgumentException("Foto no válida.");
        return Math.max(minKg, Math.min(maxKg, Math.exp(logWeight)));
    }

    public double predict(float[] first, float[] second) {
        double prediction = single(first);
        if (second != null) prediction = (prediction + single(second)) * .5;
        return Math.rint(prediction * 10.) / 10.;
    }

    @Override public synchronized void close() throws OrtException {
        if (!closed) {
            closed = true;
            try {
                session.close();
            } finally {
                options.close();
            }
        }
    }
}
