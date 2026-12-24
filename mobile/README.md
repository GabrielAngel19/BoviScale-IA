# BoviScale Campo para Android

**Versión 0.6.0 · Piloto de pruebas · Android 8.0 o superior (API 26)**

Registra bovinos, estima el peso y entrena un ajuste propio para cada rancho desde el teléfono. Una vez instalada, la aplicación trabaja sin conexión y sin una PC. Usa una báscula para comprobar las estimaciones. La meta del piloto es que al menos 90 de cada 100 animales tengan un error de hasta ±10 %.

[Descargar APK para teléfonos ARM · 34,2 MB](https://raw.githubusercontent.com/GabrielAngel19/BoviScale-IA/main/mobile/downloads/BoviScale-Campo.apk) · [Consultar SHA-256](downloads/SHA256SUMS) · [Resultados de las versiones de escritorio](../docs/resultados/README.md)

## Compartir aretes con el administrador

Los aretes son privados hasta que el colaborador active **Equipo → Compartir aretes** en un rancho vinculado. Al confirmar, se sincronizan los aretes de los registros vinculados que sigan guardados en el teléfono. El panel muestra el arete, peso de báscula, fecha, perímetro si existe y el alias del teléfono de origen.

Para retirar los aretes, toca **Ocultar aretes**. Al sincronizar, el servidor los borra de la tabla. Los pesajes y el ajuste del rancho se conservan. La opción requiere BoviScale Campo 0.4.0 o posterior. Los registros enviados desde teléfonos con 0.3.0 no contienen el arete en el servidor, hasta que el colaborador los actualice y active el permiso.

## Ver estimaciones en vivo

En un rancho vinculado, cada estimación se envía al panel por HTTPS cuando el teléfono tiene WiFi con internet. El panel consulta la actividad cada 3 segundos y muestra estado, fecha, método, estimación y peso/perímetro si se registraron. El arete original se incluye solo si está activo **Compartir aretes**. No se suben fotos ni vectores para esta vista. La actividad actual de cada teléfono dura hasta una hora. El historial guarda hasta 1,000 estimaciones por rancho durante 30 días. Sin WiFi, la estimación termina en el teléfono; esta vista no se guarda para enviar después.

## Preparar los teléfonos del equipo

1. Actualiza la app sobre la versión anterior. Conserva una copia privada del historial antes de cambiar de dispositivo. No desinstales la app para actualizar.
2. El administrador crea un grupo por rancho en el [panel de Equipo](https://boviscale-equipo-production.up.railway.app/). En **Teléfonos → Agregar** crea un código por teléfono y rancho. Envía cada código por un canal privado.
3. Con internet, abre el rancho correcto, pulsa **Equipo**, pega el código y toca **Vincular este rancho**. Verifica con el administrador que aparece como activado. Si vas a trabajar en varios ranchos, repite este paso en cada uno.
4. Ya puedes trabajar sin señal. Registra fotos, el mismo arete en todos los teléfonos y el peso de báscula del día. Si hace falta, completa el peso durante ese día en **Historial**. El contador en **Equipo** solo incluye registros listos para enviar y bajas.
5. Al recuperar señal, Android programa el envío por WiFi o datos móviles. Revisa **Equipo → Última confirmación** y los pendientes. Si la app estaba detenida a la fuerza, ábrela de nuevo. **Solicitar envío** pide un intento a Android, que puede retrasarlo por batería o red.

Solo las capturas nuevas hechas con un vínculo activo se comparten. El servidor recibe la fecha, el peso real, el perímetro opcional, un identificador derivado del arete y los vectores de las fotos. Por defecto el arete original permanece en el teléfono. En **Equipo**, cada colaborador puede autorizar **Compartir aretes** por rancho. Al activarlo se envían los aretes de los registros vinculados que conserva el teléfono y de los nuevos. El panel los muestra junto a fecha, peso, perímetro y alias del teléfono. Al elegir **Ocultar aretes**, sus valores se eliminan del panel cuando el teléfono sincroniza. Los registros borrados también solicitan eliminar sus datos centrales. El nombre local del rancho y las fotos originales permanecen en el teléfono. Los vectores también son información privada. Las capturas anteriores, las de otros ranchos y las creadas en pausa quedan fuera de los envíos. Consulta la [guía del administrador](../equipo/README.md) antes de desvincular.

[Vista de Equipo en Android 8](screenshots/Equipo.png) · [Comprobar la suma del instalador](downloads/SHA256SUMS)

## Vista de la aplicación

| Inicio | Registro | Entrenamiento | Historial |
|---|---|---|---|
| ![Crear un rancho](screenshots/Inicio.png) | ![Añadir fotos de perfil](screenshots/Registro.png) | ![Revisar los pesajes disponibles](screenshots/Entrenar.png) | ![Consultar capturas guardadas](screenshots/Historial.png) |

Capturas de la versión universal 0.2.0 en un emulador x86_64 de Android 8.0 con un rancho ficticio. La prueba en un teléfono ARM físico sigue pendiente.

## Instalación

El APK publicado pesa 34 245 103 bytes y admite teléfonos Android ARM de 64 y 32 bits (`arm64-v8a` y `armeabi-v7a`). Para un emulador x86 o x86_64, sigue las [instrucciones de compilación](#compilar-el-apk) de la versión universal.

1. Desde Android, abre el enlace del APK. Si GitHub muestra la ficha del archivo, pulsa **Download raw file**.
2. Abre `BoviScale-Campo.apk` desde Descargas. Si Android solicita autorización, permite la instalación desde la aplicación que abrió el archivo y retira ese permiso al terminar.
3. Inicia **BoviScale Campo** y crea o selecciona un rancho. Cada rancho mantiene su propio historial y ajuste. Guarda primero la captura en curso, porque cambiar de rancho borra las fotos del borrador.

Para actualizar una instalación anterior y conservar su historial, usa un APK firmado con la misma clave. Antes de desinstalar o borrar los datos de la aplicación, exporta el historial de cada rancho. La desinstalación elimina los datos locales.

## Descargar por Wi-Fi desde CachyOS con Hyprland

En la PC, conecta la Wi-Fi privada que usarás para las descargas. Desde la raíz del repositorio, comprueba el nombre de la interfaz con NetworkManager y sustituye `wlan0` si corresponde.

```sh
nmcli device status
bash mobile/hosting/install.sh wlan0
systemctl --user status boviscale-apk.service
```

El instalador copia el APK y su suma a `~/.local/share/boviscale-apk/downloads/`. El servicio de usuario de systemd arranca al iniciar sesión, sin editar la configuración de Hyprland. Vuelve a ejecutar el instalador cuando cambie el APK o quieras seleccionar otro perfil Wi-Fi.

En Android, conéctate a la misma red y abre la dirección que imprimió el instalador. Pulsa **Descargar APK**. Con Avahi activo y un teléfono compatible con mDNS, también puedes usar `http://nombre.local:8768/`, sustituyendo `nombre` por el resultado de `hostname`. Si el nombre no se resuelve, consulta la IPv4 actual con `nmcli -g IP4.ADDRESS device show wlan0` y usa `http://IP:8768/` sin el sufijo de red.

Para comprobar la descarga desde la PC, sustituye `IP` por esa dirección. Compara el resultado con [SHA256SUMS](downloads/SHA256SUMS).

```sh
curl -fsS http://IP:8768/BoviScale-Campo.apk | sha256sum
```

La PC debe permanecer encendida, despierta y conectada al perfil elegido. El servicio sigue los cambios de IPv4 y suspende las descargas al cambiar de red. Cualquier equipo de esa subred que alcance el puerto TCP 8768 puede acceder por HTTP a la portada, al APK y a su suma. Las fotos, los pesajes y las claves quedan fuera del servicio. Si la PC responde pero el teléfono no conecta, revisa el aislamiento entre clientes Wi-Fi y el cortafuegos. El instalador no modifica esas reglas.

Para apagar el servicio y desactivar el inicio automático, ejecuta `systemctl --user disable --now boviscale-apk.service`. Para volver a activarlo, usa `systemctl --user enable --now boviscale-apk.service`.

## Prueba de campo

### 1. Registro

**Revisa la foto antes de guardar.** El estimador visual de esta versión devuelve un peso incluso si la imagen no contiene un bovino. En la prueba de galería se comprobó con una captura de pantalla. Si elegiste una foto equivocada, quítala o elimina el registro y repite la captura. Usa solo pesos de báscula para entrenar.

- Escribe un arete único por animal dentro del rancho. Usa el mismo arete si vuelves a registrar ese bovino.
- Toma una o dos fotos con la cámara o selecciónalas desde la galería. Procura que se vea el cuerpo completo, sin obstáculos, con una vista de cada costado. Evita reutilizar fotos entre animales.
- Para estimar por imagen, deja vacío el perímetro. Si usas cinta, rodea el tórax justo detrás de las patas delanteras, sin comprimirlo, y registra centímetros. La aplicación admite de 70 a 300 cm. El ajuste general se obtuvo con perímetros de 153 a 230 cm. Fuera de ese intervalo hay extrapolación.
- Registra el peso real de báscula en kg si lo tienes. Se admiten de 40 a 1,300 kg. Si lo dejas pendiente, puedes completarlo en **Historial** durante el mismo día de la captura. El peso real se usa como referencia para evaluar y entrenar.

La aplicación requiere al menos una foto en todos los registros. El campo de perímetro determina cómo se calcula el peso.

| Registro | Sin ajuste local | Con ajuste local |
|---|---|---|
| Sin perímetro | **Fotos V1**. MobileNetV2 y regresión de V1. Con dos fotos se promedian las estimaciones. | **Fotos locales**. Regresión del rancho sobre los rasgos visuales combinados de las vistas. |
| Con perímetro | **Cinta general**. Se aplica una fórmula basada exclusivamente en la lectura de la cinta. | **Cinta local**. Se corrige la fórmula con el sesgo del rancho si hay cinco o más referencias con perímetro. |

### 2. Entrenar

Reúne al menos **cinco animales distintos con báscula** del mismo rancho y abre **Entrenar**. El ajuste utiliza la captura pesada más reciente por arete, hasta 200 animales. Para calibrar la cinta hacen falta cinco de esas referencias con perímetro. Si faltan, se mantiene la fórmula general de cinta.

El teléfono conserva el extractor visual de V1 y ajusta una regresión local. Las métricas de entrenamiento estiman el error dejando fuera un animal completo por turno, con todas sus vistas. El porcentaje dentro de ±10 % cuenta aciertos sobre animales evaluados. El error absoluto medio indica cuántos kg se desvía la estimación, en promedio. Para un peso real de 400 kg, el intervalo de acierto va de 360 a 440 kg.

Para evaluar el ajuste, registra otros animales antes de volver a entrenar. Separa los casos marcados como **ya entrenado**. Calcula los resultados por separado para cada rancho y modalidad. El ajuste nuevo sustituye al anterior de ese rancho. Puedes restablecer el modelo general conservando los registros.

### 3. Historial y exportación

Revisa los registros del rancho activo y completa pesajes pendientes del día. Tras agregar referencias o corregir pesos, vuelve a entrenar para incorporarlos. Si eliminas un registro se borran sus fotos y se descarta el ajuste de ese rancho.

La exportación genera un ZIP del rancho con `pesajes-piloto.csv` y las fotos en `fotos/`. Elige un destino privado. El ZIP contiene nombres de rancho, aretes, fechas, medidas e imágenes. Mantén estos archivos fuera de Git. El ZIP conserva los registros para análisis externo y excluye los vectores y el ajuste interno del dispositivo.

Tras clonar el repositorio, ejecuta `python3 model/parts/restaurar.py` desde la raíz antes de usar V3 o V4 en la PC. Este paso reconstruye y verifica los pesos de escritorio. El APK ya incluye su modelo móvil.

Para probar el ajuste de [V3 en la PC](../docs/field-bandas-v3.md), guarda el ZIP en `data/`. Selecciona referencias con dos fotos distintas y peso del mismo día. Con el entorno Python de BoviScale y al menos cinco animales válidos, ejecuta desde la raíz del proyecto, sustituyendo el archivo y el nombre del rancho.

```sh
python scripts/calibrate_v3.py data/BoviScale-referencias.zip --ranch "Rancho A" --output data/field-bandas-v3-r01
```

La calibración de [V4 en la PC](../docs/field-bandas-v4.md) exige registros generados por la versión general de V4. Las etiquetas móviles corresponden a otros modelos. Los porcentajes de V2, V3 y V4 publicados en el repositorio se refieren a las pruebas de escritorio.

## Compilar el APK

La interfaz usa React Native 0.79.6 y React 19.0.0. [CampoModule](android/src/mx/boviscale/campo/CampoModule.java) enlaza la interfaz con SQLite, la cámara, la exportación y el entrenamiento en Java. [Vision](android/src/mx/boviscale/campo/Vision.java) ejecuta MobileNetV2 en CPU con ONNX Runtime Android 1.22.0. [Trainer](android/src/mx/boviscale/campo/Trainer.java) ajusta una regresión con núcleo cuadrático sobre el logaritmo del peso. El modo cinta usa `0.0381776377 × perímetro_cm^1.8` y calibra un factor multiplicativo local.

Se necesitan Linux x86_64 con Bash, Node.js 20 o superior, npm, Python 3, JDK 17, Gradle 8.13 y Android SDK con Platform 35 y Build Tools 35.0.1. La primera compilación descarga dependencias. También se utilizan `unzip` y `sha256sum`. El directorio `model/` debe incluir `encoder.onnx` y `regressor.npz` de V1. El [conversor de pesos](android/export_model.py) utiliza la biblioteca estándar de Python.

Desde la raíz del repositorio, configura las rutas de tu equipo y ejecuta los siguientes comandos.

```sh
export JAVA_HOME=/ruta/al/jdk-17
export ANDROID_HOME=/ruta/al/android-sdk
export PATH="$JAVA_HOME/bin:$PATH"
cd mobile
npm ci --ignore-scripts
npm test
npm run apk
```

Usa el Gradle Wrapper del proyecto o define `export GRADLE_BIN=/ruta/a/gradle-8.13/bin/gradle` antes de compilar. Conserva los archivos de firma en `data/android/signing/`, fuera de Git. Una compilación local con una clave nueva tendrá una firma distinta.

| Comando desde `mobile/` | Arquitecturas | Destino desde la raíz del proyecto |
|---|---|---|
| `npm run apk` | ARM de 32 y 64 bits | `mobile/downloads/BoviScale-Campo.apk` |
| `npm run apk -- --universal` | ARM, x86 y x86_64 | `data/entrega/universal/BoviScale-Campo.apk` |

Cada variante guarda su propio `SHA256SUMS` junto al APK. La compilación universal conserva el instalador para teléfonos en `mobile/downloads/`.

El script comprueba los recursos empaquetados, el alineamiento y la firma. Comprueba los permisos de internet, estado de red y reanudación de tareas tras reiniciar. Rechaza acceso general a fotos y almacenamiento externo. Los envíos de Equipo usan únicamente HTTPS y requieren vinculación explícita. Para verificar los archivos desde `mobile/`, ejecuta lo siguiente.

```sh
(cd downloads && sha256sum --check SHA256SUMS)
"$ANDROID_HOME/build-tools/35.0.1/apksigner" verify --verbose --print-certs downloads/BoviScale-Campo.apk
```

### Evaluar el regresor móvil en la PC

La prueba opcional `python android/test/evaluate_training.py` se ejecuta desde `mobile/` con NumPy y JDK 17. Requiere las características de V1 almacenadas por la preparación de V2 y las medidas preparadas para V4. Repite cinco sorteos de 30 animales de desarrollo por colección y compara las predicciones de Java con la reserva. Este ensayo evalúa el regresor sobre vectores precalculados. Para comprobar cámara, galería, almacenamiento, navegación y exportación, repite la prueba de campo en un dispositivo.

| Modalidad local | Animales reservados por sorteo | Dentro de ±10 % en promedio | Mínimo y máximo en los cinco sorteos | Error absoluto medio |
|---|---:|---:|---:|---:|
| Dos fotos | 166 | 51.45 % | 46.39 % a 56.63 % | 45.73 kg |
| Cinta | 50 con perímetro | 89.60 % | 88.00 % a 92.00 % | 24.68 kg |

Las dos filas se refieren a grupos de distinto tamaño. En cada sorteo se usaron las mismas colecciones para ajustar y evaluar con animales separados. Se necesita una prueba con báscula en un rancho independiente para conocer el rendimiento en campo.

### Probar el APK en Android

Con el SDK y la clave de la compilación anterior, conecta un dispositivo de pruebas o inicia un emulador. Desde `mobile/`, con `adb` en el PATH, instala el APK de pruebas de la arquitectura correspondiente.

```sh
bash android/instrumentation/build.sh
case "$(adb shell getprop ro.product.cpu.abi | tr -d '\r')" in
  x86|x86_64) adb install -r ../data/entrega/universal/BoviScale-Campo.apk ;;
  *) adb install -r downloads/BoviScale-Campo.apk ;;
esac
adb install -r ../data/android/android-test.apk
adb shell am instrument -w -r mx.boviscale.campo.test/.Smoke
```

La prueba usa seis JPEG sintéticos, una base aislada y archivos temporales. Comprueba la inferencia ONNX, el entrenamiento con cinco referencias, la predicción sobre la sexta, la recarga del modelo, el contenido del ZIP, la migración de la base anterior, la cola con dos conexiones, las correcciones, bajas, pausas y el aislamiento de ranchos. El APK de instrumentación es solo para pruebas y queda fuera de Git.

## Publicar en GitHub Packages

La [ficha del instalador](downloads/README.md) incluye el enlace directo para Android. Para una versión nueva, publica primero el APK y SHA256SUMS en la rama de trabajo. Usa ese commit en los enlaces de la ficha y en el campo homepage de downloads/package.json. Actualiza la versión del paquete para que coincida con la de mobile/package.json.

Al fusionar el cambio de downloads/package.json en main, la acción comprueba que el enlace entregue el mismo APK firmado y publica el paquete en GitHub Packages. También se puede iniciar desde Actions en main. Cada versión solo puede publicarse una vez. El primer paquete puede quedar privado. Comprueba su visibilidad en Package settings antes de compartir la ficha. El enlace directo al APK del repositorio público funciona independientemente de la visibilidad del paquete.
