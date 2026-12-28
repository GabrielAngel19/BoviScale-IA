# Campo en iPhone

## Antes de salir

1. Entra en el [panel de administración](https://boviscale-equipo-production.up.railway.app/), selecciona el rancho y pulsa **Teléfonos → Agregar**. Activa **Permitir descargar los pesajes y estimaciones del rancho en este dispositivo** para quienes deban llevarse el historial. Genera un código por instalación y compártelo en privado.
2. Abre [BoviScale Campo](https://boviscale-equipo-production.up.railway.app/campo/) en Safari. Pulsa **Compartir → Agregar a Inicio** y activa **Abrir como app web** si aparece. [Guía de Apple](https://support.apple.com/es-mx/guide/iphone/iphea86e5236/ios)
3. Abre el icono de Inicio mientras tengas internet. En **Mi rancho**, espera **Lista sin conexión**. La primera descarga ocupa unos 20 MB, principalmente el modelo y su motor. Haz la vinculación desde la app instalada, porque Safari y la app pueden tener almacenes distintos.
4. Introduce el código del teléfono. La primera vinculación descarga el historial si el código tiene permiso. **Descargar datos del rancho** actualiza la copia con los pesajes de báscula y las estimaciones que conserva el panel. **Historial** muestra la copia incluso en modo avión.

## En el potrero

Elige el rancho, pulsa **Capturar**, escribe el arete y toma o elige una o dos fotos del bovino completo. El modelo visual es **Fotos V1**, el mismo MobileNetV2 y regresor de la app Android. Con dos vistas promedia ambos resultados. Si anotas el perímetro, la estimación usa **Cinta general**. Registra por separado el peso real de báscula para que ese ejemplo contribuya al entrenamiento central. La calibración del teléfono Android es propia de ese teléfono.

**Estimar y guardar** conserva el resultado, una copia JPEG de las fotos y los envíos pendientes en una misma operación local. Verás **Pendiente** en el historial mientras falta confirmación. Con la app abierta, la sincronización se reintenta al recuperar señal. Si iOS suspendió o cerró la app, abre el icono con internet o pulsa **Mi rancho → Enviar pendientes**. Un reintento usa el mismo identificador de captura. Los pesajes confirmados aparecen bajo el rancho en **Historial de pesajes**, y las estimaciones en **Bovinos estimados**. Las estimaciones conservan la fecha de campo y siguen el límite del panel de 30 días y 1,000 por rancho.

**Pruebas privadas** guarda las capturas en el dispositivo. Para compartir nuevas capturas selecciona un rancho vinculado. Las fotos quedan en el dispositivo. Con báscula se envían las medidas y los vectores que usa el entrenamiento. **Mostrar este arete en el panel** se elige en cada captura. Los datos que otros teléfonos descargan usan una referencia de bovino propia del rancho. Los aretes de sus propias capturas siguen visibles en su historial local.

En **Historial → Descargar historial CSV** puedes guardar una copia en Archivos o usar la hoja para revisar los pesos. El archivo incluye las mediciones locales y las descargadas del rancho seleccionado. Eliminar los datos del sitio o la app puede borrar las fotos y pesajes pendientes del dispositivo.

## Compilar y comprobar

El servicio de Equipo publica la PWA bajo `/campo/` en el mismo dominio HTTPS que el panel. El build empaqueta el encoder y el regresor V1 del repositorio junto con ONNX Runtime Web 1.22.0, cuya descarga verifica mediante SHA-512. La caché del service worker solo acepta los recursos públicos enumerados en el build. Los datos del rancho y las credenciales se guardan en IndexedDB. La credencial del teléfono se cifra con una clave Web Crypto no exportable.

Desde la raíz, con Python 3.12 y las dependencias de `requirements.txt`, ejecuta:

```sh
python -m equipo.build_campo
python -m unittest equipo.test_service equipo.test_training equipo.test_pwa
```

La prueba de navegador usa Playwright para Python, los navegadores de prueba y una base temporal con datos ficticios. Detiene el servidor para verificar que el modelo y el historial se pueden abrir sin red, y compara una estimación con la implementación V1 de Python.

```sh
python -m pip install playwright
python -m playwright install webkit chromium
python -m equipo.prueba_pwa webkit
python -m equipo.prueba_pwa chromium
```
