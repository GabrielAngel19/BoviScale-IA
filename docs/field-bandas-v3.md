# BoviScale IA · field-bandas-v3

Tras clonar el repositorio, [restaura y verifica los pesos](../README.md#preparar-los-pesos-de-escritorio-de-v3-y-v4) con `python3 model/parts/restaurar.py` desde la raíz antes de usar esta versión.


**21 de diciembre de 2026 · Modelo experimental para el piloto local**

V3 acertó en **49 de 166 animales (29.52 %)** en la prueba más exigente entre colecciones. V2 acertó en 16 (9.64 %). El error absoluto medio bajó de 143.12 a 90.55 kg. La mejora fue de 33 animales y 19.88 puntos porcentuales. Se necesitarían 150 aciertos para llegar al 90 % en esta muestra. Faltaron 101.

El principal riesgo es el cambio de población. Al omitir la colección de origen, V3 sobreestimó en promedio 112.44 kg en los animales de menos de 300 kg. Recomiendo usarla en paralelo con una báscula, registrar todos los errores y reservar ranchos completos para la próxima prueba.

## Qué mide cada cifra

Se usaron los mismos 834 animales y 1,668 fotos de [V2](field-bandas-v2.md). Las dos vistas de cada individuo se mantuvieron juntas. Hubo 668 animales para desarrollar los modelos y 166 reservados para comparar versiones. Cada acierto cumple `abs(estimación − peso registrado) ≤ 0.10 × peso registrado`. Para dos vistas se promedian ambas estimaciones en kg y se redondea a 0.1 kg. Los resultados incluyen los 166 animales, sin retirar los casos difíciles.

| Prueba con dos fotos | V2 | V3 | Error absoluto medio V2 | Error absoluto medio V3 |
|---|---:|---:|---:|---:|
| Se excluye cada origen del ajuste y de la selección de parámetros de transferencia | 16/166 (9.64 %) | **49/166 (29.52 %)** | 143.12 kg | 90.55 kg |
| Se excluye cada origen solo del ajuste, con parámetros elegidos en las cuatro fuentes de desarrollo | 16/166 (9.64 %) | 64/166 (38.55 %) | 143.12 kg | 65.48 kg |
| Fuentes conocidas, modelos exportados con los 668 animales | 127/166 (76.51 %) | 128/166 (77.11 %) | 29.95 kg | 29.82 kg |

En la primera fila se ajustaron cuatro versiones temporales. Para cada colección excluida, se eligieron la regularización y el balance de V3 con las tres restantes, omitiendo una a la vez en la validación interna. Se reentrenó con esas tres y se predijeron los animales de prueba de la cuarta. La configuración de referencia de V2 se mantuvo fija. La segunda fila mide el efecto de permitir que los animales de desarrollo del origen excluido influyan en los hiperparámetros. La diferencia de 15 aciertos indica sensibilidad a esa decisión.

La tercera fila mide el rendimiento directo de los modelos disponibles en el piloto. Se relejeron las 332 fotos originales, se verificaron sus huellas SHA-256 y se compararon las predicciones con las de las representaciones almacenadas. Con una sola foto, V3 acertó en 125/166 de fuentes conocidas y en 43/166 en la prueba más exigente.

**Límite de la evidencia.** Los conjuntos cambian de raza, peso, cámara, encuadre y entorno a la vez. Carecemos de identificadores fiables de ranchos independientes y de evidencia de báscula individual para CID y Multi-View Cow. El diseño, la familia de modelos y el umbral de distancia se exploraron usando las cuatro colecciones de desarrollo. Los 166 animales de comparación ya se habían evaluado en V2. La prueba anidada reduce el sesgo de selección de parámetros, pero sigue siendo una simulación interna. El [informe de auditoría](auditoria-datasets-y-linea-base.md) detalla la procedencia y los descartes.

### Resultados al excluir el origen también de la selección de parámetros

| Colección omitida | Aciertos V2 | Aciertos V3 | V3 dentro de ±10 % | Error absoluto medio V3 | Sesgo V3 |
|---|---:|---:|---:|---:|---:|
| CID | 7/102 | 13/102 | 12.75 % | 89.35 kg | +76.11 kg |
| CowDB | 7/31 | 17/31 | 54.84 % | 64.34 kg | +57.85 kg |
| CowDatabase2 | 0/19 | 18/19 | 94.74 % | 29.95 kg | −12.37 kg |
| Multi-View Cow | 2/14 | 1/14 | 7.14 % | 239.59 kg | +139.94 kg |

El promedio con el mismo peso para cada colección fue de 42.37 % en V3 y 10.93 % en V2. El porcentaje por animal es menor porque CID concentra 102 de los 166 casos. En Multi-View Cow se perdió un acierto. Su error medio, las oclusiones y los ángulos de captura aconsejan revisar las etiquetas y mejorar el protocolo de fotografía antes de ampliar el entrenamiento.

| Peso registrado | Aciertos V3 | Error absoluto medio | Sesgo medio |
|---|---:|---:|---:|
| Menos de 300 kg | 6/99 | 112.44 kg | +112.44 kg |
| 300 a menos de 500 kg | 19/39 | 58.33 kg | +35.70 kg |
| 500 a 650 kg | 23/25 | 41.89 kg | −26.62 kg |
| Más de 650 kg | 1/3 | 192.57 kg | −192.57 kg |

## Cuánto ayuda la báscula del rancho

Se simuló la llegada a cada colección con 5, 10, 20 o 30 animales de referencia **por colección**. En cada repetición se muestrearon únicamente individuos de desarrollo. Los modelos locales se entrenaron solo con esos pares y pesos. Se evaluaron los mismos 166 animales reservados en cinco repeticiones con semillas 20261221–20261225. El rango muestra la variación entre selecciones de referencias. Las repeticiones reutilizan los animales de prueba.

| Referencias por origen | Mediana local sin fotos | Regresor local V2 | Regresor local V3 | Rango de V3 | Error absoluto medio V3 |
|---:|---:|---:|---:|---:|---:|
| 5 | 42.29 % | 47.35 % | 48.55 % | 39.76–54.82 % | 52.38 kg |
| 10 | 45.78 % | 51.69 % | 53.98 % | 45.18–59.64 % | 46.50 kg |
| 20 | 45.66 % | 57.71 % | 60.72 % | 50.60–68.07 % | 40.55 kg |
| 30 | 47.83 % | 63.25 % | **63.86 %** | 56.02–66.87 % | 37.56 kg |

Con 30 referencias, V3 promedió 65.10 % en CID, 65.16 % en CowDB, 94.74 % en CowDatabase2 y 10.00 % en Multi-View Cow. En CowDatabase2, la mediana de los pesajes locales por sí sola ya daba 93.68 %. La concentración de pesos puede producir porcentajes altos incluso sin interpretar la foto.

Para la siguiente prueba de campo, recopilar dos fotos laterales de cuerpo completo, una por costado, y una lectura de báscula del mismo día por animal. Cubrir especialmente los extremos del rango, registrar cámara, rancho, arete y fecha, y separar los ranchos de validación antes de ajustar. Medir primero la versión general. Después, en una prueba distinta, reservar 30 referencias por rancho y comparar las dos versiones en los demás animales. Publicar aciertos, error y sesgo por rancho y banda, con sus denominadores.

## Usar V3 y calibrar una copia por rancho

El [modelo general](../model/field-bandas-v3/) ocupa unos 126 MiB y funciona localmente en CPU. El [README](../README.md) explica cómo seleccionarlo. En el piloto se elige una versión para capturar y otra para analizar el historial. El servicio de Railway y la versión predeterminada siguen en V1.

1. En el piloto, use el mismo nombre de rancho y un arete único por bovino. Conserve las dos fotos, registre el peso de báscula y marque la fecha real del pesaje.
2. Exporte el ZIP del piloto con las referencias de calibración antes de capturar los animales de evaluación. Guárdelo de forma privada. El script selecciona todas las referencias válidas del rancho en ese archivo.
3. Desde la raíz del proyecto, en un entorno con las dependencias de `requirements.txt`, ejecute el siguiente ejemplo en Linux. Cambie la ruta del archivo y el nombre del rancho por los del piloto.

```sh
export OPENBLAS_NUM_THREADS=1
python scripts/calibrate_v3.py data/boviscale-piloto.zip --ranch "Rancho A" --output data/field-bandas-v3-r01
BOVISCALE_MODEL_DIR=data/field-bandas-v3-r01 python pilot.py
```

4. Seleccione `field-bandas-v3-r01` para las nuevas capturas del mismo rancho. Compare con báscula en animales diferentes de las referencias y conserve el identificador de la versión. Use un directorio nuevo por cada ajuste.

El lector acepta casos con dos fotografías guardadas y peso de 40 a 1,300 kg del mismo día. Conserva la última captura elegible de cada arete, rechaza fotos repetidas por contenido y omite las estimaciones previas. El mínimo técnico de cinco referencias corresponde al experimento más pequeño. El ZIP puede aportar hasta 512 MiB de fotografías seleccionadas. La copia calibrada guarda representaciones visuales y pesos del regresor, sin imágenes ni aretes. Conviene mantenerla en `data/`, fuera de Git. El modelo local se aplica a toda foto enviada a esa versión. El piloto no cambia de versión automáticamente al seleccionar otro rancho.

## Funcionamiento

- V3 conserva la segmentación de [V2](field-bandas-v2.md) y añade [DINOv2-small de Meta](https://huggingface.co/facebook/dinov2-small) con [pesos ONNX de Xenova](https://huggingface.co/Xenova/dinov2-small). Las dos redes permanecen congeladas. Se entrenan regresores sobre el logaritmo del peso. [Créditos y licencia](licenses/DINOv2-NOTICE.md).
- En cada foto se calcula la distancia coseno a sus cinco vecinas más cercanas usando las características de V2. Cada distancia se divide por la distancia media de esa vecina a cinco fotos de otros individuos del entrenamiento. Se excluyen ambas vistas del propio animal al calcular esas escalas. Si el promedio supera 3, V3 usa la regresión lineal sobre el token global de DINOv2. En caso contrario usa la regresión cuadrática de V2. La distancia indica semejanza visual y carece de interpretación como probabilidad de acierto.
- El ajuste de transferencia explora 32 combinaciones de regularización y potencia del balance por banda. Elige la mayor tasa media de aciertos dando el mismo peso a cada colección omitida y desempata por menor error absoluto. El modelo general eligió regularización 8 y factores proporcionales a la frecuencia de banda elevada a −1.25. Las frecuencias y el intercepto se calculan dentro de cada ajuste.
- Sobre los 668 animales de desarrollo, V3 obtuvo 279/668 (41.77 %) al omitir colecciones y 523/668 (78.29 %) al rotar cinco pliegues por animal. V2 obtuvo 68/668 y 524/668. En la reserva, la regresión de transferencia se activó en 332/332 fotos al excluir la fuente y en 1/332 con fuentes conocidas.
- La versión calibrada ajusta un regresor cuadrático nuevo sobre las referencias locales. Combina a partes iguales los productos escalares de V2 y de los perfiles horizontal y vertical de los parches de DINOv2. Usa regularización 0.008 y pesos uniformes. Esta configuración se eligió en simulaciones con animales de desarrollo. En todos los modos el peso estimado por foto se limita a 40–1,300 kg.

## Reproducir la evaluación

Desde la raíz del proyecto, con Python 3.12, prepare los datos y el modelo de [V2](field-bandas-v2.md#reproducción-local) hasta completar `train_v2.py`. Se reutilizan `manifest.csv`, `rgb.npy`, `features.npz`, `features.onnx` y la carpeta del modelo de `data/field-bandas-v2/`. Los pesos de DINOv2 están incluidos en el modelo. La extracción verifica la huella del archivo antes de procesar las imágenes.

```sh
export OPENBLAS_NUM_THREADS=1
archivo="${FARMBOVI_ZIP:-data/Datasets_FarmBovi.zip}"
mkdir -p data/field-bandas-v3
cp model/field-bandas-v3/dino.onnx data/field-bandas-v3/dino.onnx
python scripts/encode_v3.py
python scripts/train_v3.py
python scripts/evaluate_v3.py "$archivo"
python scripts/evaluate_transfer.py
python -m unittest discover -s tests -v
```

El entrenamiento guarda la exportación en `data/field-bandas-v3/field-bandas-v3/`. La copia del piloto en `model/field-bandas-v3/` se verificó contra una segunda exportación. La ejecución se comprobó en el piloto y la API con una y dos vistas de las cuatro fuentes. La prueba del ZIP usó datos de ejemplo en una base temporal.

| Archivo de `data/field-bandas-v3/` | Contenido |
|---|---|
| `development.json`, `validation.csv`, `animal_cv.csv`, `source_cv.csv` | Selección y validación con 668 animales |
| `nested_metrics.json`, `nested_predictions.csv`, `nested_validation_*.csv` | Prueba anidada y parámetros elegidos sin cada colección |
| `test_metrics.json`, `known_predictions.csv`, `source_out_predictions.csv` | Prueba de los modelos exportados y prueba con parámetros fijos |
| `references.csv`, `calibration.csv` | Identificadores de referencias y resultados por tamaño, semilla, fuente y modalidad |
