# BoviScale IA

Modelo experimental de estimación del peso bovino. Recibe una o dos fotografías del mismo bovino y devuelve un peso en kg. Con dos fotos promedia las dos predicciones. La versión predeterminada, `field-bandas-v1`, utiliza MobileNetV2 en ONNX y un regresor Ridge.

## BoviScale Campo para iPhone y web

Abre la [aplicación de campo](https://boviscale-equipo-production.up.railway.app/campo/) en Safari y elige **Compartir → Agregar a Inicio**. Desde el icono instalado, entra con internet en **Mi rancho**. Espera **Lista sin conexión**, vincula el código de tu teléfono y descarga el historial. En campo puedes estimar por foto, guardar pesajes y exportar el historial en CSV. Al abrir la aplicación con conexión, los pendientes llegan al panel. [Guía de instalación y uso](equipo/PWA.md)

## BoviScale Campo para Android

**Versión 0.6.0** · [APK firmado para el equipo](https://raw.githubusercontent.com/GabrielAngel19/BoviScale-IA/main/mobile/downloads/BoviScale-Campo.apk) · [Guía de sincronización y entrenamiento](equipo/README.md)

La pestaña **Equipo** permite vincular teléfonos, compartir de forma opcional el arete y ver estimaciones recientes y su historial por rancho en el panel cuando tienen WiFi con internet. Los pesajes nuevos se guardan sin señal y se envían cuando vuelve internet. Cada rancho tiene su propio ajuste central, independiente del entrenamiento del teléfono. El historial anterior y las pruebas sin vinculación permanecen locales.

[Guía de instalación y entrenamiento](mobile/README.md) · [Verificar SHA-256](mobile/downloads/SHA256SUMS)

La app en React Native funciona sin conexión. Crea un rancho, guarda una o dos fotos por arete y registra el peso de báscula del mismo día. Con cinco bovinos distintos ya puedes entrenar el ajuste de ese rancho. En **Historial** puedes exportar las fotos y los pesajes a un ZIP.

En el teléfono se usa el extractor visual de V1 y se entrena un regresor local. Con perímetro se utiliza un cálculo independiente basado en la cinta. V4 completo se prueba en la computadora. Las mediciones de campo siguen siendo necesarias para comprobar la meta del 90 % dentro de ±10 %.

## Preparar los pesos de escritorio de V3 y V4

Después de clonar el repositorio, ejecuta una vez desde la raíz con Python 3.9 o posterior.

```sh
python3 model/parts/restaurar.py
python3 model/parts/restaurar.py --verificar
```

Los dos modelos comparten los mismos pesos DINOv2. Estos pesos y el regresor V4 se distribuyen en fragmentos con sumas SHA-256. El script los verifica antes de crear los tres archivos de uso local. Conserva los archivos existentes si hay diferencias. Se necesitan unos 273 MB libres y un sistema de archivos compatible con enlaces duros. En Windows sustituye `python3` por `py -3`. El APK, V1 y V2 se pueden usar directamente.

## Probar field-bandas-v4 con fotos y cinta opcional

V4 estima el peso a partir de una o dos fotos y permite añadir el perímetro torácico en centímetros. El piloto distingue la lectura de la cinta de las dimensiones estimadas por imagen. Con dos fotos, V4 alcanzó **80.12 %** de aciertos dentro de ±10 % en fuentes conocidas y **41.57 %** al excluir cada colección del ajuste y de la selección de parámetros. Con cinta se obtuvo 92 % en 50 casos de fuentes conocidas y 64 % al omitir su origen. Falta validar la meta en ranchos independientes.

Con las dependencias de `requirements.txt` instaladas, ejecute desde la raíz del repositorio en Linux o macOS.

```sh
OPENBLAS_NUM_THREADS=1 BOVISCALE_MODEL_DIR=model/field-bandas-v4 python pilot.py
```

En Windows con PowerShell, ejecute lo siguiente.

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
$env:BOVISCALE_MODEL_DIR = "model/field-bandas-v4"
.\.venv\Scripts\python.exe pilot.py
```

Abra [el piloto local](http://127.0.0.1:8766/) y seleccione `field-bandas-v4`. Deje el perímetro vacío si no tomó una medida real. Consulte la [guía de V4](docs/field-bandas-v4.md) para calibrar por rancho con el CSV del piloto, interpretar los resultados y reproducir el entrenamiento. La API acepta el campo opcional `girth_cm` con V4. Railway sigue con V1.

## Probar field-bandas-v3 con datos de otro origen

V3 combina MobileNetV2 y DINOv2. En la prueba que excluyó cada colección del ajuste y de la elección de parámetros de transferencia, acertó dentro de ±10 % en **49/166 animales (29.52 %)** frente a 16/166 de V2. En fuentes conocidas alcanzó 128/166 (77.11 %). Estos resultados son experimentales. Aún falta validar con báscula en ranchos independientes.

Con las dependencias de `requirements.txt` instaladas, ejecute desde la raíz del repositorio en Linux o macOS.

```sh
BOVISCALE_MODEL_DIR=model/field-bandas-v3 python pilot.py
```

En Windows con PowerShell, use los siguientes comandos.

```powershell
$env:BOVISCALE_MODEL_DIR = "model/field-bandas-v3"
.\.venv\Scripts\python.exe pilot.py
```

Abra [el piloto](http://127.0.0.1:8766/), seleccione `field-bandas-v3` para la captura y el análisis, y conserve ambas fotos si desea calibrar el modelo. La [guía de V3](docs/field-bandas-v3.md) describe el ajuste por rancho con el ZIP del piloto, las pruebas y la reproducción del entrenamiento. El contenedor predeterminado de Railway sigue usando V1.

## Probar field-bandas-v2 en el piloto local

`field-bandas-v2` incorpora segmentación y regresión con un núcleo cuadrático. En la prueba interna con dos fotos acertó dentro de ±10 % en 127 de 166 casos (76.51 %). Al reentrenar dejando fuera cada colección por turnos, el acierto en las fuentes omitidas fue del 10.18 %. Su uso en ranchos nuevos requiere validación con báscula. Consulte los [resultados y la guía de entrenamiento](docs/field-bandas-v2.md).

Con las dependencias de `requirements.txt` instaladas, ejecute en Linux desde la raíz del repositorio:

```sh
BOVISCALE_MODEL_DIR=model/field-bandas-v2 python pilot.py
```

En Windows con PowerShell:

```powershell
$env:BOVISCALE_MODEL_DIR = "model/field-bandas-v2"
.\.venv\Scripts\python.exe pilot.py
```

Abra [el piloto local](http://127.0.0.1:8766/) y elija `field-bandas-v2` en **Versión del modelo** y en **Versión para el análisis**. El piloto ofrece ambas versiones. Con la misma variable, `python remote_api.py` sirve exclusivamente la versión seleccionada y requiere `BOVISCALE_API_KEY`. El contenedor de Railway incluye únicamente V1.

## Desplegar la API en Railway

El servicio ejecuta `field-bandas-v1` en CPU y carga los pesos incluidos en Git al arrancar. El contenedor sirve la API de inferencia. El piloto con cámara y su historial se ejecutan por separado. Para este servicio basta una instancia, sin base de datos ni volumen.

1. En el proyecto de Railway donde quieras alojar el modelo, añade un servicio desde **GitHub Repo** y selecciona **GabrielAngel19/BoviScale-IA**, rama **main**. Si Railway solicita acceso al repositorio privado, selecciona ese repositorio en GitHub. [Crear un proyecto en Railway](https://railway.com/new)
2. En **Variables**, crea `BOVISCALE_API_KEY` con un secreto aleatorio de al menos 32 caracteres de `A-Z`, `a-z`, `0-9`, `_` o `-`. Para generar uno y copiarlo al portapapeles desde PowerShell con el entorno local preparado, ejecuta `.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))" | Set-Clipboard`. Guarda la clave en tu gestor de contraseñas y pégala en Railway. La clave corresponde al servidor que llama al modelo.
3. Pulsa **Deploy** tras guardar la variable. Usa la raíz del repositorio y deja los comandos de compilación y arranque con sus valores predeterminados. Railway lee `railway.json`, construye el Dockerfile y comprueba `/healthz`. Waitress escucha en el puerto de la variable `PORT`, con 8080 como valor predeterminado. [Configuración de Railway](https://docs.railway.com/config-as-code/reference)
4. Para probar desde tu PC, ve a **Settings → Networking → Generate Domain**. Si Railway pide un puerto de destino, usa el puerto del servicio. Para llamadas desde otro servicio del mismo proyecto y entorno también puedes usar el dominio privado asignado por Railway y el puerto del modelo. [Red pública](https://docs.railway.com/networking/public-networking) · [Red privada](https://docs.railway.com/networking/private-networking)

### Comprobar el despliegue desde PowerShell

Introduce el dominio HTTPS generado y la ruta de una foto lateral de un bovino. El primer comando HTTP debe devolver `{"status":"ok"}`. El segundo debe devolver `estimated_weight_kg`. Para probar dos vistas, añade la foto del lado opuesto al mismo arreglo `images`. Cada imagen puede pesar hasta 8 MiB.

```powershell
$base = (Read-Host 'URL HTTPS del servicio en Railway').TrimEnd('/')
Invoke-RestMethod "$base/healthz"

$foto = Get-Item -LiteralPath (Read-Host 'Ruta de la foto JPEG, PNG o WebP')
$imagenes = @([Convert]::ToBase64String([IO.File]::ReadAllBytes($foto.FullName)))
$clave = Read-Host 'BOVISCALE_API_KEY' -AsSecureString
$headers = @{ Authorization = 'Bearer ' + [Net.NetworkCredential]::new('', $clave).Password }
Invoke-RestMethod "$base/api/predict" -Method Post -Headers $headers -ContentType 'application/json' -Body (@{ images = $imagenes } | ConvertTo-Json -Compress)
```

Si el servicio falla al arrancar, revisa en los logs de Railway que `BOVISCALE_API_KEY` esté configurada. Un HTTP 401 en la predicción indica que falta la clave correcta. Un HTTP 422 indica que la foto no se pudo procesar.

**Integración con GanaBivi.** La versión revisada del backend (`d7da546`) envía un objeto `image` y espera `estimated_weight` y `weight_unit`. Para usar este despliegue desde el apartado de pesaje hace falta adaptar también la autenticación, convertir la solicitud al arreglo `images` y leer `estimated_weight_kg` de la respuesta.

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
