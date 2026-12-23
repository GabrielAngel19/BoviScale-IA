package mx.boviscale.campo;

import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.WindowInsets;

import com.facebook.react.ReactActivity;

public final class MainActivity extends ReactActivity {
    @Override protected String getMainComponentName() { return "BoviScaleCampo"; }

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(null);
        // Android 15 dibuja bajo las barras. Mantener botones y teclado dentro del área útil.
        if (Build.VERSION.SDK_INT >= 35) {
            View content = findViewById(android.R.id.content);
            content.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets safe = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(safe.left, safe.top, safe.right, safe.bottom);
                return insets;
            });
            content.requestApplyInsets();
        }
    }
}
