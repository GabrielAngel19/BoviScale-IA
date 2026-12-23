package mx.boviscale.campo;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.util.UUID;

/** Cada cámara invitada recibe acceso a un único JPEG temporal, nunca al historial. */
public final class CaptureProvider extends ContentProvider {
    private static final String AUTHORITY = "mx.boviscale.campo.capture";

    static File directory(Context context) {
        return new File(context.getCacheDir(), "capturas");
    }

    static Uri create(Context context) throws IOException {
        File dir = directory(context);
        String name = UUID.randomUUID().toString().replace("-", "") + ".jpg";
        if ((!dir.isDirectory() && !dir.mkdirs()) || !new File(dir, name).createNewFile()) {
            throw new IOException("No se pudo reservar espacio para la cámara.");
        }
        return new Uri.Builder().scheme("content").authority(AUTHORITY).appendPath(name).build();
    }

    static File capture(Context context, Uri uri) {
        if (uri == null || !"content".equals(uri.getScheme()) || !AUTHORITY.equals(uri.getAuthority())
                || uri.getQuery() != null || uri.getFragment() != null || uri.getEncodedPath() == null
                || !uri.getEncodedPath().matches("/[0-9a-f]{32}\\.jpg")) {
            return null;
        }
        return new File(directory(context), uri.getLastPathSegment());
    }

    @Override public boolean onCreate() {
        return true;
    }

    @Override public String getType(Uri uri) {
        return capture(getContext(), uri) == null ? null : "image/jpeg";
    }

    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File file = capture(getContext(), uri);
        if (file == null || !file.isFile()) throw new FileNotFoundException("Captura no disponible.");
        // No permitir recrear un archivo que ya se descartó.
        int flags = ParcelFileDescriptor.parseMode(mode) & ~ParcelFileDescriptor.MODE_CREATE;
        return ParcelFileDescriptor.open(file, flags);
    }

    @Override public Cursor query(Uri uri, String[] columns, String where, String[] args, String order) {
        File file = capture(getContext(), uri);
        if (file == null || !file.isFile()) return null;
        if (columns == null) columns = new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor result = new MatrixCursor(columns, 1);
        MatrixCursor.RowBuilder row = result.newRow();
        for (String column : columns) {
            if (OpenableColumns.DISPLAY_NAME.equals(column)) row.add(file.getName());
            else if (OpenableColumns.SIZE.equals(column)) row.add(file.length());
            else row.add(null);
        }
        return result;
    }

    @Override public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException();
    }

    @Override public int update(Uri uri, ContentValues values, String where, String[] args) {
        throw new UnsupportedOperationException();
    }

    @Override public int delete(Uri uri, String where, String[] args) {
        throw new UnsupportedOperationException();
    }
}
