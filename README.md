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

## Abrir el piloto desde el celular con Tailscale

La PC ejecuta el modelo y guarda los pesajes. El celular usa su propia cámara y envía las fotos por HTTPS. Mantén la PC encendida y conectada mientras trabajas. Instala [Tailscale](https://tailscale.com/download) en ambos equipos, inicia sesión con la misma cuenta y activa la conexión.

**1. Inicia el piloto móvil en la PC.** Abre PowerShell en la carpeta del repositorio con el entorno `.venv` preparado como se indica arriba. Este bloque obtiene el nombre privado de tu PC y limita el acceso a tu cuenta:

```powershell
$estado = tailscale status --json | ConvertFrom-Json
if ($estado.BackendState -ne 'Running') { throw 'Conecta Tailscale en la PC.' }
$dns = $estado.Self.DNSName.TrimEnd('.')
$id = [string]$estado.Self.UserID
$env:BOVISCALE_PILOT_TAILSCALE_LOGIN = $estado.User.$id.LoginName
if (-not $env:BOVISCALE_PILOT_TAILSCALE_LOGIN) { throw 'Inicia sesión con tu cuenta personal de Tailscale.' }
$origen = "https://${dns}:8443"
Write-Host "Enlace para el celular: $origen/"
.\.venv\Scripts\python.exe pilot.py --port 8768 --tailscale-origin $origen
```

Deja abierta esta terminal. El puerto local 8768 se reserva para la instancia que verifica la identidad del celular.

**2. Habilita el enlace privado.** En una segunda ventana de PowerShell, revisa los servicios existentes. Si el puerto HTTPS 8443 ya sirve otra aplicación, elige otro puerto libre y sustitúyelo también en `$origen` antes de iniciar el piloto.

```powershell
tailscale serve status
tailscale serve --bg --https=8443 http://127.0.0.1:8768
```

Si Tailscale solicita habilitar HTTPS, abre el enlace que muestra, completa la autorización y repite el comando. La salida debe indicar que la dirección está disponible dentro de tu red privada. [Referencia de Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve)

**3. Toma la foto.** Con Tailscale conectado en el celular, abre la dirección HTTPS que imprimió la PC en Chrome o Safari. Pulsa **Abrir cámara para foto 1**, permite el acceso a la cámara, toma la foto y pulsa **Estimar y guardar**. Puedes añadir la foto del lado opuesto antes de guardar. Si recibes HTTP 403, comprueba que el celular usa la misma cuenta de Tailscale y el enlace HTTPS con el puerto indicado.

**4. Detén el acceso móvil.** Ejecuta el siguiente comando en la segunda terminal para retirar el enlace del piloto. Después pulsa **Ctrl+C** en la terminal de Python. Para volver a usarlo, repite los pasos 1 y 2.

```powershell
tailscale serve --https=8443 off
```

## Ejecutar la API

Con Docker, ejecuta estos comandos desde el directorio del repositorio. Define primero la variable de entorno `BOVISCALE_API_KEY` con un secreto aleatorio de al menos 32 caracteres alfanuméricos, guiones o guiones bajos.

```sh
docker build -t boviscale-ia .
docker run --rm -p 127.0.0.1:8080:8080 -e BOVISCALE_API_KEY boviscale-ia
```

`GET /healthz` comprueba la disponibilidad. Envía `POST /api/predict` con el encabezado `Authorization: Bearer <clave>` y un cuerpo JSON como `{"images":["<foto en Base64>"]}`. El servicio acepta JPEG, PNG y WebP y devuelve `{"estimated_weight_kg":369.1}` como formato de respuesta. Para uso remoto, publica el contenedor detrás de HTTPS.

## Pesos y limitaciones

Los archivos de inferencia son `model/encoder.onnx` y `model/regressor.npz`. El modelo puede subestimar animales pesados, especialmente cuando cambia el rancho de captura. Su precisión con ganado local sigue pendiente de validación con báscula.
