# BoviScale IA

Modelo experimental de estimación del peso bovino. Esta versión, `field-bandas-v1`, utiliza MobileNetV2 en ONNX y un regresor Ridge. Recibe una o dos fotografías del mismo bovino y devuelve un peso en kg. Con dos fotos promedia las dos predicciones.

## Abrir el piloto con cámara en Windows

Con Git y Python 3.12 instalados, abre PowerShell. La primera vez, clona el repositorio privado con una cuenta que tenga acceso e instala las dependencias:

```powershell
git clone https://github.com/GabrielAngel19/BoviScale-IA.git
cd BoviScale-IA
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Desde esa carpeta, inicia el piloto y deja la terminal abierta:

```powershell
.\.venv\Scripts\python.exe pilot.py
```

Abre [el piloto local](http://127.0.0.1:8766/). En **Fotos del animal**, pulsa **Abrir cámara para foto 1**, concede el permiso del navegador y pulsa **Tomar foto**. Puedes repetir la toma, agregar una segunda del lado opuesto o elegir archivos guardados. Completa el arete, el rancho y la fecha, y pulsa **Estimar y guardar**.

El piloto carga los pesos de `model/` directamente. El historial se guarda en `data/field-pilot.sqlite3` en tu equipo. Solo conserva las imágenes en el historial si marcas la opción correspondiente. Para detener el piloto, pulsa **Ctrl+C**. Si el puerto está ocupado, usa `pilot.py --port 8767` y abre [el puerto alternativo](http://127.0.0.1:8767/).

## Ejecutar la API

Con Docker, ejecuta estos comandos desde el directorio del repositorio. Define primero la variable de entorno `BOVISCALE_API_KEY` con un secreto aleatorio de al menos 32 caracteres alfanuméricos, guiones o guiones bajos.

```sh
docker build -t boviscale-ia .
docker run --rm -p 127.0.0.1:8080:8080 -e BOVISCALE_API_KEY boviscale-ia
```

`GET /healthz` comprueba la disponibilidad. Envía `POST /api/predict` con el encabezado `Authorization: Bearer <clave>` y un cuerpo JSON como `{"images":["<foto en Base64>"]}`. El servicio acepta JPEG, PNG y WebP y devuelve `{"estimated_weight_kg":369.1}` como formato de respuesta. Para uso remoto, publica el contenedor detrás de HTTPS.

## Pesos y limitaciones

Los archivos de inferencia son `model/encoder.onnx` y `model/regressor.npz`. El modelo puede subestimar animales pesados, especialmente cuando cambia el rancho de captura. Su precisión con ganado local sigue pendiente de validación con báscula.
