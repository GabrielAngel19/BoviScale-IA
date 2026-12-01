# BoviScale IA

Modelo experimental de estimación del peso bovino. Esta versión, `field-bandas-v1`, utiliza MobileNetV2 en ONNX y un regresor Ridge. Recibe una o dos fotografías del mismo bovino y devuelve un peso en kg. Con dos fotos promedia las dos predicciones.

## Ejecutar la API

Con Docker, ejecuta estos comandos desde el directorio del repositorio. Define primero la variable de entorno `BOVISCALE_API_KEY` con un secreto aleatorio de al menos 32 caracteres alfanuméricos, guiones o guiones bajos.

```sh
docker build -t boviscale-ia .
docker run --rm -p 127.0.0.1:8080:8080 -e BOVISCALE_API_KEY boviscale-ia
```

`GET /healthz` comprueba la disponibilidad. Envía `POST /api/predict` con el encabezado `Authorization: Bearer <clave>` y un cuerpo JSON como `{"images":["<foto en Base64>"]}`. El servicio acepta JPEG, PNG y WebP y devuelve `{"estimated_weight_kg":369.1}` como formato de respuesta. Para uso remoto, publica el contenedor detrás de HTTPS.

## Pesos y limitaciones

Los archivos de inferencia son `model/encoder.onnx` y `model/regressor.npz`. El modelo puede subestimar animales pesados, especialmente cuando cambia el rancho de captura. Su precisión con ganado local sigue pendiente de validación con báscula.
