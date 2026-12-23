# BoviScale IA · Auditoría de datasets y línea base

**Fecha:** 21 de diciembre de 2026<br>
**Modelo:** `field-bandas-v1` (MobileNetV2 + Ridge, CPU, sin segmentación activa)<br>
**Objetivo:** al menos 90 % de predicciones con error relativo absoluto menor o igual al 10 %.

## Resultado principal

En 834 registros individuales procedentes de cuatro fuentes con etiquetas numéricas de peso, el modelo acertó en 329 con dos fotografías (39.45 %) y en 308 con una fotografía (36.93 %). Su brecha observada con dos fotos es de **50.55 puntos porcentuales**. Para alcanzar el objetivo en esa misma muestra se requerirían al menos 751 aciertos, es decir, 422 adicionales.

| Modalidad | Casos válidos | Aciertos ±10 % | Dentro de ±10 % | Brecha | MAE (kg) | MAPE | Sesgo (kg) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Una foto | 834 | 308 | 36.93 % | 53.07 pp | 61.80 | 22.60 % | +5.85 |
| Dos fotos | 834 | 329 | 39.45 % | 50.55 pp | 56.89 | 21.11 % | +0.15 |

Esta es una línea base descriptiva de los archivos aportados, con duplicados conocidos excluidos. El repositorio carece de un manifiesto histórico de entrenamiento y del conjunto original de prueba. Por tanto, se desconoce si el modelo ya vio estos animales. Las etiquetas de CID y Multi-View no acreditan en los archivos revisados que cada peso proceda de una báscula. El resultado no demuestra la precisión independiente en los ranchos donde se quiere utilizar BoviScale.

El subconjunto de fuentes con columna de peso vivo (CowDB y CowDatabase2, 249 registros con ambas fotos) alcanzó 51.00 %, con una foto, y 56.63 %, con dos. Este resultado también está condicionado por el origen de las muestras y por el desconocimiento del historial de entrenamiento.

## 1. Alcance del inventario

Se indexaron 57,342 entradas de archivo de `Datasets_FarmBovi.zip` y sus contenedores internos. Se incluyen archivos de código, metadatos, miniaturas, imágenes, nubes 3D y duplicados. No representan 57,342 animales ni 57,342 fotografías únicas.

Se obtuvieron los directorios centrales completos de las dos colecciones ZIP más grandes (`archive.zip` y `repositorio de ganados.zip`) sin copiar sus decenas de gigabytes. Se revisaron las asociaciones de nombres, tamaños y CRC de sus archivos. La integridad de cada carga binaria de estas dos colecciones, la revisión visual de cada fotografía y los ocho JSON COCO de BMGF quedan pendientes. Para los cuatro conjuntos de anotaciones YOLO de menor tamaño se comprobaron los archivos de imagen con Pillow, las asociaciones imagen-etiqueta y las coordenadas de las anotaciones.

Las 3,544 entradas RGB de CID, CowDatabase, CowDB, CowDatabase2 y Multi-View fueron legibles al decodificarlas o comprobar la coincidencia CRC/tamaño con una imagen ya decodificada. Las 360 imágenes de Multi-View fueron legibles, aunque 14 superan los 8 MiB. Se excluyeron las imágenes de profundidad de esta comprobación RGB.

### Fuentes de datos y destino propuesto

| Fuente | Contenido y hallazgos | Destino |
|---|---|---|
| CID | 513 filas con peso, 4 fotos por ID, 2,052 fotos vinculadas a la tabla. Hay 4 fotos de un ID adicional sin correspondencia exacta. 507 machos y 6 hembras. Pesos de 150–816 kg. | Regresión con revisión del origen de etiquetas. |
| Multi-View Cow | 72 IDs, 360 fotos, 5 ángulos por ID, referencias completas. Pesos de 40–1,300 kg. Algunas vistas son del mismo lado y otras contienen obstáculos o más animales. | Regresión y pruebas de robustez. Confirmar pesos reales. |
| CowDatabase | 103 registros Hereford, 243–605 kg. RGB, profundidad, nube de puntos y mediciones manuales. Las 206 fotos laterales evaluadas coinciden con fotos de CowDB (CRC, tamaño y peso). | Mantener una sola identidad canónica con CowDB. |
| CowDB | 154 registros Hereford, 243–605 kg. Incluye tres vistas RGB y profundidad, además de morfometría. | Regresión y aprendizaje de medidas corporales. |
| CowDatabase2 | 119 carpetas Angus, 96 valores numéricos de peso vivo. 95 filas tienen identificador de captura entero y dos vistas RGB asociables. La fila restante (626 kg) tiene identificador `42.52`, ambiguo. Rango de las etiquetas 556–746 kg. | Regresión y morfometría. Validar asociación por `Frame number`. |
| BMGF-LivestockWeight-CV (`archive.zip`) | 26,966 entradas, con 19,443 JPG, 7,513 PNG, 8 JSON COCO, documentación PDF y README. 4,840 entradas JPG adicionales coinciden en CRC y tamaño. | Segmentación, puntos anatómicos y aprendizaje auxiliar. Peso de referencia pendiente de verificar contra báscula. |
| Cow Segmentation (`archive1.zip`) | 269 fotos anotadas (229 entrenamiento, 40 validación) y 89 fondos. 269 etiquetas poligonales válidas y sin imágenes anotadas faltantes. La carpeta de etiquetas se llama `lables`. | Entrenamiento de segmentación. |
| Cow Weight Detect | 1,000 imágenes con polígonos y cinco clases de peso. Se encontraron inconsistencias entre los intervalos de clase y el peso nominal del nombre. | Depurar antes de usar. Puede ayudar a segmentación. |
| Cow Weight OBB | 749 imágenes, 390 nombres fuente normalizados y cuatro clases de partes corporales. 80 filas de anotación incumplen el formato o rango de coordenadas esperado. | Detección de regiones anatómicas tras depuración. |
| Cow Pose Estimation | 1,771 imágenes con 20 puntos anatómicos. 1,787 filas de anotación válidas. Hay solapamiento de imágenes fuente y vídeos entre particiones. | Reparticionar por vídeo e individuo antes de entrenar. |
| Nelore Supplementation | 390 registros longitudinales de 26 IDs y 15 períodos, con pesos, suplemento y variables climáticas. | Análisis de crecimiento. No tiene fotografías bovinas asociadas. |
| Dual-View RGB Images | Código de arquitectura de dos ramas y cuatro filas de ejemplo en CSV. No están las imágenes de las cuatro filas. | Referencia de implementación. |
| DML4cattle-identification | Modelos serializados, código, métricas, embeddings y gráficos de identificación. | Investigación de identificación bovina. No se ejecutó código ni se deserializaron pesos externos. |
| Smart-Herbo | Código y recursos de aplicación móvil. | Referencia de software. No se identificó un dataset de pares imagen/peso utilizable. |

### Duplicación y fugas de información

- `repositorio de ganados.zip`: las 3,800 entradas coinciden por ruta, CRC y tamaño con archivos de la colección ya expandida.
- `CID.zip`: las 4,631 entradas también coinciden con la copia ya expandida. El TAR interno de CID contiene las mismas 2,056 rutas de JPEG y tamaños, una comprobación de coincidencia de inventario.
- CowDatabase y CowDB: las 103 identidades de CowDatabase tienen ambas fotos laterales duplicadas en CowDB, sin conflicto de peso en dichas fotos. Se evaluaron como comparación separada, pero se excluyó CowDatabase del total.
- Cow Weight Detect y Cow Weight OBB: los 1,000 y 749 nombres normalizados, respectivamente, coinciden con nombres de BMGF. Los archivos de Roboflow pueden incluir redimensionado o aumentos. Deben mantenerse agrupados con la fuente de origen.
- Cow Pose Estimation: 191 nombres fuente normalizados aparecen en varias particiones y 122 grupos de identificador de vídeo aparecen en varias particiones. La partición proporcionada debe rehacerse.
- Cow Weight Detect: 143 grupos de identificador nominal aparecen en más de una partición. La identidad real debe resolverse antes de dividir.

### Calidad de etiquetas de BMGF y derivados

La colección BMGF es útil para aprender forma corporal. El documento del proyecto (`BMGF-LivestockWeight-CV.pdf`) describe una metodología de estimación volumétrica mediante longitud del tronco y perímetro torácico, y distingue esta magnitud del peso vivo. Por ese motivo, los pesos nominales codificados en los nombres no se incorporaron a la evaluación principal de BoviScale hasta verificar su procedimiento de medición. Fuente: [Cattle Weight Detection Model + Dataset](https://www.kaggle.com/datasets/sadhliroomyprime/cattle-weight-detection-model-dataset-12k).

Las 7,513 imágenes del árbol Pixel tienen 7,513 máscaras homónimas y no se detectaron máscaras huérfanas por nombre. El árbol Vector también contiene anotaciones COCO y copias.

| Lote BMGF | Claves de observación nominales (ID, peso, sexo) | Intervalo nominal | Menos de 300 kg |
|---|---:|---:|---:|
| B2 | 516 | 61–481 kg | 508 |
| B3 | 2,604 | 36–621 kg | 2,571 |
| B4 | 1,950 | 69–307 kg | 1,948 |

Las claves de observación no equivalen a animales independientes, porque se repiten identificadores y hay sufijos de sesión. En B3, por ejemplo, solo se identificaron 514 tokens de ID para 2,604 claves nominales.

En Cow Weight Detect hay 1,149 filas de anotación, de las cuales seis incumplen las comprobaciones de formato o rango. Se detectaron tres archivos de etiquetas vacíos, 804 filas en las que la clase discrepa del intervalo que sugeriría el nombre de archivo y 73 filas cuyo peso nominal está fuera de las cinco clases declaradas. Estos resultados requieren inspección de los originales antes de reutilizar las clases como supervisión de peso.

## 2. Evaluación del modelo

Se ejecutó el encoder ONNX y el regresor incluidos en Git con las dependencias fijadas del proyecto (Python 3.12, ONNX Runtime 1.22.1). Los resultados utilizan `inference.estimate_photo`, el preprocesamiento original y el promedio y redondeo de `inference.estimate_weight`. Se comprobó además el contrato HTTP real con Flask: una foto de CID devolvió 220.6 kg y las dos fotos correspondientes devolvieron 258.0 kg, valores idénticos a los almacenados.

Se definieron las vistas previamente a las predicciones. Se utilizó el índice 0 y 3 de CID, las vistas izquierda y derecha de los conjuntos RGB-D, y los ángulos 1 y 3 de Multi-View. En Multi-View no todas las segundas vistas muestran el lado opuesto. Se calcularon 1,874 resultados individuales, con 1,668 combinaciones CRC/tamaño distintas. Todas las fotos seleccionadas produjeron un peso finito. Se reutilizaron los resultados de las fotos duplicadas.

Seis fotos originales de Multi-View superan los 8 MiB permitidos por la API. Se incluyeron en la prueba directa de inferencia. Si se restringe la evaluación de dos fotos a archivos compatibles con ese límite, quedan 830 casos, 329 aciertos (39.64 %).

### Resultados por fuente

| Dataset | Casos | Una foto ±10 % | Dos fotos ±10 % | Aciertos con dos | MAE dos fotos (kg) | MAPE dos fotos |
|---|---:|---:|---:|---:|---:|---:|
| CID | 513 | 33.92 % | 34.89 % | 179 | 50.32 | 19.57 % |
| CowDB | 154 | 42.86 % | 46.10 % | 71 | 55.84 | 12.75 % |
| CowDatabase2 | 95 | 64.21 % | 73.68 % | 70 | 48.51 | 7.81 % |
| Multi-View Cow | 72 | 9.72 % | 12.50 % | 9 | 116.99 | 67.55 % |
| **Total deduplicado conocido** | **834** | **36.93 %** | **39.45 %** | **329** | **56.89** | **21.11 %** |
| CowDatabase (comparación duplicada, fuera del total) | 103 | 41.75 % | 39.81 % | 41 | 62.61 | 14.60 % |

### Resultados por banda de peso

| Peso de etiqueta | Registros | Aciertos ±10 % (dos fotos) | MAE (kg) | Sesgo (kg) |
|---|---:|---:|---:|---:|
| <300 kg | 495 | 171 / 495 (34.55 %) | 47.41 | +32.24 |
| 300 a <500 kg | 195 | 80 / 195 (41.03 %) | 57.09 | −24.60 |
| 500 a 650 kg | 123 | 70 / 123 (56.91 %) | 69.18 | −54.55 |
| >650 kg | 21 | 8 / 21 (38.10 %) | 206.48 | −206.23 |

Aunque el sesgo agregado es cercano a cero, los errores de las bandas se compensan. Las predicciones de dos fotos abarcan aproximadamente 120.3–726.4 kg mientras las etiquetas abarcan 40–1,300 kg. Se observa una contracción de las estimaciones hacia pesos intermedios. El rango de más de 650 kg tiene solamente 21 casos y alta incertidumbre.

## 3. Prioridades para el siguiente modelo

1. Crear un manifiesto canónico de individuos y sesiones. Registrar procedencia, peso y unidad, método de medida, raza, sexo, vista, fecha, referencia de escala y grupo de duplicación. Resolver etiquetas inconsistentes antes de entrenar.
2. Separar entrenamiento, validación y prueba por identidad, vídeo y fuente o rancho. Si se usa un dataset para ajustar modelos, reservar un conjunto externo nuevo y mantenerlo sellado para la evaluación final.
3. Incrementar el número de bovinos pesados y ligeros con imágenes y báscula del mismo día. La fuente CID aporta 440 animales por debajo de 300 kg y solo dos por encima de 650 kg. Evitar que la franja de menor peso domine la selección del modelo.
4. Entrenar la segmentación con las máscaras depuradas de Cow Segmentation y BMGF y reentrenar Ridge con ese mismo preprocesamiento. Comparar con la línea base original sobre los mismos individuos.
5. Evaluar un regresor no lineal, características anatómicas, escala física y fusión de vistas complementarias. Medir cada modificación independientemente para identificar qué mejora aporta.
6. Validar el modelo en ganado local con el piloto de báscula. Reportar aciertos ±10 %, MAE, MAPE, sesgo, intervalos de incertidumbre, cobertura y desempeño por rango, raza y rancho. La promoción a producción debe sustentarse en la prueba independiente.

## 4. Reproducción y resultados

Los archivos originales, las predicciones actuales y los artefactos de inferencia no se modificaron. El análisis genera archivos locales en `data/audit/`, directorio excluido de Git.

Usar Python 3.12 con las dependencias de `requirements.txt` y `openpyxl` 3.1.5. Desde la raíz del repositorio:

```bash
python scripts/audit_inventory.py /ruta/Datasets_FarmBovi.zip
python scripts/audit_labels.py
python scripts/evaluate_baseline.py /ruta/Datasets_FarmBovi.zip \
  --multiview "data/audit/cache/512f0093-961978093-Multi-View Cow Image Dataset for AI-Based Weight E.zip" \
  --angles 1 3
python scripts/audit_rgb.py /ruta/Datasets_FarmBovi.zip
```

| Archivo | Contenido |
|---|---|
| `data/audit/inventory.csv` | Inventario completo de directorios centrales y miembros de TAR, con tamaños y CRC cuando están disponibles. |
| `data/audit/archives.json` | Inventario de contenedores y archivos duplicados, incluido el método de lectura de los ZIP grandes. |
| `data/audit/label_audit.json` | Validación de etiquetas auxiliares, cobertura, duplicación y recuentos por lote. |
| `data/audit/rgb_quality.csv` y `rgb_quality.json` | Estado de decodificación y tamaño de las fotos RGB de las fuentes de regresión. |
| `data/audit/photo_predictions.csv` | Peso de referencia, predicción individual, vista, ruta y CRC por fotografía. |
| `data/audit/animal_predictions.csv` | Predicción y error por ID y modalidad de captura. |
| `data/audit/baseline_metrics.json` | Métricas por fuente, banda y agregado, con intervalos Wilson descriptivos. |
| `data/audit/model.json` | Hashes SHA-256 de los dos artefactos de inferencia. |

Commit de referencia: `9333bc7627070edb018d82e7134250da94d2a7ef`.
