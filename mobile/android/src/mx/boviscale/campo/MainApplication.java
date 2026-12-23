package mx.boviscale.campo;

import android.app.Application;
import com.facebook.react.JSEngineResolutionAlgorithm;
import com.facebook.react.ReactApplication;
import com.facebook.react.ReactHost;
import com.facebook.react.ReactNativeHost;
import com.facebook.react.ReactPackage;
import com.facebook.react.shell.MainReactPackage;
import com.facebook.react.soloader.OpenSourceMergedSoMapping;
import com.facebook.soloader.SoLoader;
import java.io.IOException;
import java.util.Arrays;
import java.util.List;

public final class MainApplication extends Application implements ReactApplication {
    private final ReactNativeHost host = new ReactNativeHost(this) {
        @Override public boolean getUseDeveloperSupport() { return false; }
        @Override protected List<ReactPackage> getPackages() {
            return Arrays.asList(new MainReactPackage(), new CampoPackage());
        }
        @Override protected JSEngineResolutionAlgorithm getJSEngineResolutionAlgorithm() {
            return JSEngineResolutionAlgorithm.HERMES;
        }
    };

    @Override public ReactNativeHost getReactNativeHost() { return host; }
    @Override public ReactHost getReactHost() { return null; }
    @Override public void onCreate() {
        super.onCreate();
        try {
            SoLoader.init(this, OpenSourceMergedSoMapping.INSTANCE);
        } catch (IOException ex) {
            throw new IllegalStateException("No se pudieron cargar las bibliotecas de Android.", ex);
        }
    }
}
