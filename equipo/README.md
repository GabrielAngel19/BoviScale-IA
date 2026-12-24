# Equipo de campo · BoviScale 0.6.0

[Panel privado](https://boviscale-equipo-production.up.railway.app/) · [APK de pruebas para Android ARM](https://raw.githubusercontent.com/GabrielAngel19/BoviScale-IA/main/mobile/downloads/BoviScale-Campo.apk) · [Guía del teléfono](../mobile/README.md)

Cada teléfono estima peso y guarda fotos y pesajes aunque no haya internet y la PC esté apagada. Cuando está vinculado y tiene WiFi con internet, cada estimación se refleja en el panel en unos segundos. Antes de salir a campo se necesita conexión para instalar la app y vincular cada rancho. El servidor trabaja con independencia del servidor de descarga WiFi de la PC.

## Puesta en marcha

1. Abre el panel por HTTPS e ingresa la clave de administración. Resguárdala en un gestor de contraseñas. El personal solo necesita un código de vinculación propio. El panel cierra la sesión tras 15 minutos de inactividad.
2. Crea un grupo con un alias para cada rancho. Usa el mismo grupo para todas las personas que pesen en ese rancho. No combines ranchos porque los mismos aretes se interpretarían como el mismo animal.
3. En **Teléfonos → Agregar** asigna un alias, genera el código y compártelo en privado. Caduca a las 48 horas si no se activa. Solo sirve en la instalación que lo activó. En el panel solo se muestra al crearlo. Si se pierde, revoca el acceso y genera otro.
4. En Android abre el rancho que corresponde al código y entra en **Equipo**. Pega el código y confirma. Prueba el proceso con un primer pesaje conocido y comprueba que aparezca en **Actualizar**. Para comprobar la desconexión, registra el pesaje en modo avión y vuelve a activar la red. **Equipo** muestra el número de cambios pendientes y la última confirmación. Un envío durante una interrupción puede reintentarse.
5. Revisa **Pesajes recibidos** y **Bovinos distintos**. Al distribuir el trabajo usa siempre el mismo identificador de animal, incluyendo ceros iniciales. Al corregir un peso del día, la nueva revisión sustituye la anterior. Borrar una captura vinculada solicita su baja en el próximo envío. Un pesaje anterior del mismo bovino puede volver a ser la referencia.

**Pausar** retiene los pendientes y las correcciones de capturas vinculadas. Las capturas creadas en pausa permanecen privadas incluso al reanudar. Un envío en curso podría terminar. **Desvincular** descarta pendientes y deja intacto el historial local y lo ya recibido en el servidor. Para retirar un teléfono, espera a que termine de sincronizar, desvincúlalo y revócalo en el panel. En caso de pérdida, revoca el acceso de inmediato. Si se retira un acceso con envíos pendientes, el historial local sigue disponible para exportarlo en privado.

## Flujo y privacidad

- Al actualizar desde 0.2.0 se conserva la base SQLite. Los registros anteriores y las capturas sin vincular quedan fuera de la cola aunque se editen después.
- La captura, su identificador aleatorio y las revisiones se guardan en una transacción. Solo se envían capturas con peso real de báscula entre 40 y 1300 kg. El trabajo de [Android](https://developer.android.com/reference/android/app/job/JobInfo.Builder) requiere red, se conserva al reiniciar y aplica reintentos. La batería, el modo de datos y una detención forzada pueden retrasarlo. Abre la app y pulsa **Solicitar envío** para volver a programarlo.
- Al calcular una estimación, la app envía por HTTPS y solo por WiFi validada su estado, fecha, peso estimado, método, perímetro y peso de báscula si se anotaron. El arete original solo se incluye si el colaborador activó **Compartir aretes**; en caso contrario viaja un HMAC propio del grupo. Se conserva solo la última actividad de cada teléfono durante una hora y no se envían fotos ni vectores en este flujo. Sin WiFi, la actividad no se pone en cola.
- Los pesajes listos para entrenar se envían por HTTPS con fecha, peso real, perímetro opcional, identificador del registro, revisión, versión del extractor y uno o dos vectores de 1280 valores. El arete se sustituye por un HMAC propio del grupo salvo que el colaborador autorice compartirlo. Las fotos originales, el ZIP y el ajuste del teléfono permanecen locales. Los vectores y los identificadores derivados siguen siendo privados.
- El código y el material de vinculación se cifran con una clave de [Android Keystore](https://developer.android.com/privacy-and-security/keystore). El servidor conserva la huella de cada código y lo vincula a un identificador aleatorio de instalación. No incluye la clave de administración en la app. No hay acceso de lectura a los datos de otros colaboradores desde los teléfonos.
- El servidor confirma el UUID y revisión solo al completar la transacción del pesaje, informe y modelo. Las revisiones atrasadas no sobrescriben las nuevas. Una baja retira los datos del registro y conserva el identificador y la revisión para evitar que reaparezca por reintentos.
- Los datos del volumen se conservan entre despliegues. El modelo privado contiene vectores derivados de animales. No lo publiques en GitHub. No hay caducidad automática de pesajes ni copia externa configurada por este cambio. Vigila el espacio y organiza respaldos privados antes de la campaña.

## Historial de aretes y pesajes

El panel lista los pesajes enviados por cada grupo y permite buscar por arete compartido. El administrador ve fecha, peso real, perímetro y alias del teléfono. Los grupos quedan aislados y los registros borrados se retiran del listado. Los aretes autorizados se guardan en la base persistente de acceso restringido del servidor y se muestran solo en el panel con acceso de administración. En la primera apertura, la migración existente añade la columna privada sin alterar los datos ni el informe de entrenamiento.

Un código antiguo de Android no comparte el arete. Para usar esta opción, actualiza el teléfono a 0.4.0 o posterior y deja que termine la sincronización. En la app el colaborador puede retirar el arete con **Ocultar aretes**.

## Actividad en vivo

Con el panel abierto, el administrador consulta el rancho seleccionado cada 3 segundos. La vista muestra una fila por teléfono con su estado, hora, arete autorizado, estimación, peso de báscula, perímetro y método. El estado **Estimando…** aparece antes de terminar la inferencia; al finalizar se actualiza con el resultado. Una fila se elimina al revocar el teléfono y caduca tras una hora. La actividad no modifica ni reentrena el modelo central; el pesaje se procesa por la cola normal de sincronización.

La sección **Bovinos estimados** guarda las estimaciones completas recibidas durante los últimos 30 días, hasta 1,000 por rancho. Permite buscar los aretes que se compartieron y muestra el resultado, método, fecha, perímetro y peso de báscula si se escribió durante la captura. Al ocultar aretes se borran sus valores originales de este historial, pero quedan la estimación y sus medidas. Al revocar un teléfono se conserva su historial de estimaciones.

## Entrenamiento e interpretación

Se entrena un candidato privado por rancho desde 5 bovinos distintos, con hasta 200 bovinos. Se elige el pesaje más reciente por identificador y, a igualdad de fecha, el último cambio recibido. Se excluyen vistas repetidas. Una corrección o baja recalcula el candidato. Si quedan menos de 5 animales válidos, se retira el modelo descargable. El número de versión cuenta cambios aceptados en el conjunto.

La ruta visual usa las características de MobileNetV2 de field-bandas-v1 y ajusta una regresión regularizada con núcleo cuadrático. La ruta de cinta calibra aparte el factor de perímetro de V4, con al menos 5 medidas. En cada validación se aparta un bovino completo por turno. El panel compara cada candidato con su base en los mismos animales, con aciertos dentro de ±10 % y error absoluto medio en kg. El ajuste de vuelta en el teléfono se realiza en **Entrenar** con sus propios datos. El candidato central se puede descargar como NPZ y consultar mediante equipo.training.predict. No reemplaza automáticamente la app, la API V1 ni el modelo de escritorio V4.

Los datos numéricos de MobileNetV2 no permiten volver a entrenar el extractor de imágenes ni reconstruir el conjunto de entrenamiento de V4. Un resultado del panel es una validación interna, no demuestra el 90 % en ranchos nuevos.

## Reproducción y operación

Desde la raíz, con Python 3.12 y las dependencias de requirements.txt instaladas, ejecuta lo siguiente. Las pruebas usan datos ficticios y directorios temporales.

```sh
OPENBLAS_NUM_THREADS=1 python -B -m unittest equipo.test_training equipo.test_service -v
(cd mobile && npm test)
```

Para una instancia propia, usa equipo/Dockerfile con la raíz del repositorio como contexto. En Railway define ese archivo por servicio y monta [un volumen persistente](https://docs.railway.com/volumes) en /data con una sola réplica. El contenedor prepara una carpeta privada y baja privilegios antes de escuchar. Usa PORT=8080, la ruta de salud /healthz y el arranque python -m equipo.service. La API de inferencia mantiene su Dockerfile y arranque predeterminados. Comprueba el dominio HTTPS antes de distribuir la app. Si cambia el dominio, cambia ORIGIN en TeamSync.java y vuelve a compilar y firmar Android.

Genera la credencial fuera del repositorio. El siguiente ejemplo crea una clave para una instancia nueva y muestra únicamente la huella que se configura como CAMPO_ADMIN_SHA256. Para rotarla, genera otra en una ruta nueva y sustituye la huella en el servicio. Las invitaciones son independientes.

```sh
umask 077
mkdir -p data/equipo
python3 - <<'PY'
from hashlib import sha256
from secrets import token_urlsafe
key = token_urlsafe(32)
with open("data/equipo/Administrador.txt", "x") as f:
    print(key, file=f)
print(sha256(key.encode()).hexdigest())
PY
```

El despliegue de Equipo está fijado a una revisión concreta. Antes de actualizarlo, comprueba el volumen, las pruebas y los cambios propuestos. Tras fusionar esta versión, el enlace del panel apunta al APK firmado de la versión 0.6.0 en la rama principal.
