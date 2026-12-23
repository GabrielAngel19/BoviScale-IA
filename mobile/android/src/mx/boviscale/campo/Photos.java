package mx.boviscale.campo;

import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorSpace;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.media.ExifInterface;
import android.net.Uri;
import android.provider.MediaStore;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;

/** Fotos de campo. La captura original vive en caché, la copia de trabajo se guarda sin EXIF. */
public final class Photos {
    private static final int CAMERA_FLAGS = Intent.FLAG_GRANT_READ_URI_PERMISSION
            | Intent.FLAG_GRANT_WRITE_URI_PERMISSION;
    private static final int MAX_SIDE = 1600;
    private static final int MAX_INPUT_BYTES = 48 * 1024 * 1024;

    private Photos() {}

    public static Intent camera(Context context) throws IOException {
        Uri output = CaptureProvider.create(context);
        Intent intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
        intent.putExtra(MediaStore.EXTRA_OUTPUT, output);
        intent.setClipData(ClipData.newRawUri("Fotografía", output));
        return intent.addFlags(CAMERA_FLAGS);
    }

    public static Intent gallery() {
        return new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("image/*").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
    }

    /** Llamar también si el usuario cancela la cámara o falla el procesamiento. */
    public static void discardCapture(Context context, Uri capture) {
        File file = CaptureProvider.capture(context, capture);
        if (file == null) return;
        context.revokeUriPermission(capture, CAMERA_FLAGS);
        file.delete();
    }

    public static void purge(Context context) {
        long limit = System.currentTimeMillis() - 24L * 60 * 60 * 1000;
        File[] files = CaptureProvider.directory(context).listFiles();
        if (files == null) return;
        for (File file : files) {
            if (file.isFile() && file.lastModified() < limit) file.delete();
        }
    }

    private static void copyInput(Context context, Uri input, File copy) throws IOException {
        if (input == null || !"content".equals(input.getScheme())) {
            throw new IOException("Selecciona una imagen de la cámara o de la galería.");
        }
        try (InputStream in = context.getContentResolver().openInputStream(input);
             FileOutputStream out = new FileOutputStream(copy)) {
            if (in == null) throw new IOException("No se pudo acceder a la foto.");
            byte[] buffer = new byte[32768];
            int count, total = 0;
            while ((count = in.read(buffer)) != -1) {
                total += count;
                if (total > MAX_INPUT_BYTES) throw new IOException("La imagen supera 48 MiB.");
                out.write(buffer, 0, count);
            }
            if (total == 0) throw new IOException("La foto está vacía. Repite la captura.");
        }
    }

    private static Bitmap decode(File photo, int side) throws IOException {
        String path = photo.getAbsolutePath();
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(path, options);
        int w = options.outWidth, h = options.outHeight;
        if (w < 1 || h < 1 || w > 32768 || h > 32768 || (long) w * h > 150_000_000L) {
            throw new IOException("La foto no se puede abrir o su resolución es demasiado alta.");
        }
        // Limitar memoria antes de cargar los píxeles, incluso en cámaras de alta resolución.
        int sample = 1;
        while (Math.max(w, h) / sample >= 2 * side || (w / sample) * (h / sample) > 4_000_000) {
            sample *= 2;
        }
        options.inJustDecodeBounds = false;
        options.inSampleSize = sample;
        options.inPreferredColorSpace = ColorSpace.get(ColorSpace.Named.SRGB);
        Bitmap bitmap = BitmapFactory.decodeFile(path, options);
        if (bitmap == null) throw new IOException("No se pudo decodificar la fotografía.");
        return bitmap;
    }

    private static int orientation(File file) {
        try {
            ExifInterface exif = new ExifInterface(file.getAbsolutePath());
            return exif.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
        } catch (IOException ignored) {
            // Algunas versiones de Android decodifican PNG y WebP sin admitir su EXIF.
            return ExifInterface.ORIENTATION_NORMAL;
        }
    }

    private static Bitmap orient(Bitmap source, int orientation) {
        int w = source.getWidth(), h = source.getHeight();
        float scale = Math.min(1f, (float) MAX_SIDE / Math.max(w, h));
        Matrix matrix = new Matrix();
        boolean swap = false;
        switch (orientation) {
            case ExifInterface.ORIENTATION_FLIP_HORIZONTAL: matrix.setScale(-1, 1); break;
            case ExifInterface.ORIENTATION_FLIP_VERTICAL: matrix.setScale(1, -1); break;
            case ExifInterface.ORIENTATION_ROTATE_180: matrix.setRotate(180); break;
            case ExifInterface.ORIENTATION_ROTATE_270: matrix.setRotate(270); swap = true; break;
            case ExifInterface.ORIENTATION_TRANSPOSE:
            case ExifInterface.ORIENTATION_TRANSVERSE:
            case ExifInterface.ORIENTATION_ROTATE_90:
                matrix.setRotate(90);
                swap = true;
                if (orientation == ExifInterface.ORIENTATION_TRANSPOSE) matrix.postScale(-1, 1);
                if (orientation == ExifInterface.ORIENTATION_TRANSVERSE) matrix.postScale(1, -1);
                break;
        }
        int outW = Math.max(1, Math.round((swap ? h : w) * scale));
        int outH = Math.max(1, Math.round((swap ? w : h) * scale));
        Bitmap result = Bitmap.createBitmap(outW, outH, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(result);
        canvas.drawColor(Color.rgb(124, 116, 104));
        matrix.preTranslate(-w / 2f, -h / 2f);
        matrix.postScale(scale, scale);
        matrix.postTranslate(outW / 2f, outH / 2f);
        canvas.drawBitmap(source, matrix, new Paint(Paint.FILTER_BITMAP_FLAG));
        return result;
    }

    /** Ejecutar fuera del hilo de la interfaz. Conserva la foto anterior si hay un error. */
    public static void prepare(Context context, Uri input, File destination) throws IOException {
        File dir = CaptureProvider.directory(context);
        File parent = destination.getAbsoluteFile().getParentFile();
        if (parent == null || (!dir.isDirectory() && !dir.mkdirs())
                || (!parent.isDirectory() && !parent.mkdirs())) {
            throw new IOException("No se pudo crear la carpeta de fotos.");
        }
        File copy = File.createTempFile("entrada", ".tmp", dir);
        File pending = null;
        Bitmap source = null, result = null;
        try {
            copyInput(context, input, copy);
            source = decode(copy, MAX_SIDE);
            result = orient(source, orientation(copy));
            source.recycle();
            source = null;
            // Recodificar los píxeles elimina también ubicación y metadatos de la cámara.
            pending = File.createTempFile(".foto", ".tmp", parent);
            try (FileOutputStream out = new FileOutputStream(pending)) {
                if (!result.compress(Bitmap.CompressFormat.JPEG, 92, out)) {
                    throw new IOException("No se pudo guardar la foto como JPEG.");
                }
                out.getFD().sync();
            }
            if (pending.length() == 0 || pending.length() > 8 * 1024 * 1024 || !pending.renameTo(destination)) {
                throw new IOException("No se pudo guardar la foto. Revisa el espacio disponible.");
            }
        } catch (SecurityException error) {
            throw new IOException("Ya no hay acceso a la imagen. Selecciónala de nuevo.", error);
        } catch (IllegalArgumentException error) {
            throw new IOException("El archivo no contiene una foto compatible.", error);
        } finally {
            if (source != null) source.recycle();
            if (result != null) result.recycle();
            if (pending != null) pending.delete();
            copy.delete();
        }
    }
}
