# BoviScale IA · field-bandas-v2

**Entrenamiento del 21 de diciembre de 2026. Versión experimental para el piloto local.**

Con dos fotos por animal, V2 situó **127 de 166 estimaciones dentro de ±10 %** del peso registrado (76.51 %). V1 acertó en 75 casos (45.18 %) sobre esas mismas fotografías. Para alcanzar el 90 % en 166 casos se necesitan 150 aciertos. Faltaron 23.

La prueba anterior de V1 sobre 834 registros dio 39.45 %. La comparación de este informe usa los 166 casos reservados para V2. Se desconoce el solapamiento del entrenamiento original de V1 con estos datos. El resultado se refiere a fotografías de las cuatro colecciones estudiadas. Una prueba adicional con fuentes omitidas muestra una fuerte dependencia de las condiciones de captura y la población.

## Dos pruebas con alcances distintos

| Evaluación con dos vistas | Aciertos | Dentro de ±10 % | Error absoluto medio |
|---|---:|---:|---:|
| V2 en individuos reservados de las cuatro fuentes | 127/166 | 76.51 % | 29.95 kg |
| V2 reentrenada omitiendo una fuente cada vez, en desarrollo | 68/668 | 10.18 % | 145.77 kg |

En el segundo experimento se ajustaron cuatro regresores con la configuración seleccionada. Cada uno aprendió de tres colecciones y predijo los animales de la cuarta, usando solo el conjunto de desarrollo. Los aciertos fueron 26/411 en CID, 42/123 en CowDB, 0/76 en CowDatabase2 y 0/58 en Multi-View Cow. Las colecciones cambian simultáneamente de entorno, raza, distribución de peso y protocolo fotográfico. Este resultado indica riesgo de generalización y no permite aislar la causa ni asignar una precisión a un rancho nuevo.

La prioridad para validar el uso en campo es registrar tomas laterales de cuerpo completo y peso de báscula del mismo día en varios ranchos, con cobertura especial por encima de 650 kg. Reservar ranchos completos antes de cualquier ajuste con esos datos. Mantener V2 como opción del piloto durante esa evaluación.

## Comparación en los 166 casos reservados

Un acierto cumple `abs(estimación − peso registrado) / peso registrado ≤ 0.10`. La primera vista define la modalidad de una foto. Para dos fotos se promedian los dos pesos en kg y se redondea una vez a 0.1 kg, igual que en la API. Las 332 fotografías se leyeron de los archivos originales y las dos versiones produjeron una estimación en todos los casos.

| Versión | Fotos | Aciertos | Dentro de ±10 % | MAE | Error porcentual absoluto medio | Sesgo |
|---|---:|---:|---:|---:|---:|---:|
| V1 | 1 | 67 | 40.36 % | 58.32 kg | 22.34 % | +12.24 kg |
| V2 | 1 | 124 | 74.70 % | 31.52 kg | 12.00 % | −4.54 kg |
| V1 | 2 | 75 | 45.18 % | 51.31 kg | 20.69 % | +5.20 kg |
| V2 | 2 | 127 | 76.51 % | 29.95 kg | 11.71 % | −5.39 kg |

Con dos fotos, V2 corrigió 62 errores de V1 y perdió 10 aciertos. La mejora neta fue de 52 casos, o 31.33 puntos porcentuales. El intervalo descriptivo de Wilson del 95 % para V2 es 69.50–82.31 %, suponiendo independencia entre animales. Este intervalo no recoge el cambio de rancho.

| Colección | Casos | Aciertos V1 | Aciertos V2 | V2 dentro de ±10 % | MAE de V2 |
|---|---:|---:|---:|---:|---:|
| CID | 102 | 38 | 86 | 84.31 % | 14.49 kg |
| CowDB | 31 | 18 | 21 | 67.74 % | 36.57 kg |
| CowDatabase2 | 19 | 16 | 18 | 94.74 % | 25.05 kg |
| Multi-View Cow | 14 | 3 | 2 | 14.29 % | 134.55 kg |

CID aportó 48 de los 52 aciertos netos adicionales. En las dos colecciones con columna explícita de peso vivo (CowDB y CowDatabase2), V2 acertó en 39/50 frente a 34/50 de V1. La documentación de CID y Multi-View no permite confirmar que cada etiqueta proceda de báscula. Multi-View incluye tomas con oclusiones, otros animales y ángulos que pueden mostrar el mismo costado.

| Banda por peso registrado | Desarrollo | Factor de entrenamiento | Prueba | Aciertos V2 con dos fotos | MAE de V2 | Sesgo de V2 |
|---|---:|---:|---:|---:|---:|---:|
| Menos de 300 kg | 396 | 0.721 | 99 | 75/99 (75.76 %) | 18.90 kg | +6.96 kg |
| 300 a menos de 500 kg | 156 | 1.149 | 39 | 31/39 (79.49 %) | 33.34 kg | −9.67 kg |
| 500 a 650 kg | 98 | 1.450 | 25 | 19/25 (76.00 %) | 44.09 kg | −20.37 kg |
| Más de 650 kg | 18 | 3.384 | 3 | 2/3 (66.67 %) | 232.30 kg | −232.30 kg |

El sesgo es estimación menos etiqueta. En la última banda hay solo tres casos. Para un animal de Multi-View, etiquetado con 950 kg, V2 predijo 344.2 kg. En esta banda el MAE de V1 fue de 157.73 kg. Las fotografías y el origen de esa etiqueta requieren revisión antes de interpretar este error como una medida de rendimiento para todo el ganado pesado.

## Preparación y entrenamiento

- Se reconstruyeron pares a partir de los CSV y libros de mediciones. Las vistas son 0 y 3 en CID, izquierda y derecha en CowDB y CowDatabase2, y ángulos 1 y 3 en Multi-View. Cada registro conserva fuente, ID, peso, tipo de etiqueta, banda, rutas y hashes SHA-256. Los únicos predictores usados son visuales.
- Se excluyeron 103 pares completos de CowDatabase idénticos a CowDB mediante SHA-256 de ambas fotos y verificación de peso. Se apartaron un registro de CID por falta de peso y la captura ambigua 42.52 de CowDatabase2. Quedaron 834 identificadores y 1,668 fotos de contenido distinto. Una coincidencia visual entre animales con identificadores distintos y archivos recodificados sigue siendo posible.
- Con semilla 20261221 se reservó aproximadamente el 20 % de cada combinación de colección y banda. Se mantuvieron juntas las dos vistas de cada individuo. Para seleccionar el modelo se usaron cinco particiones rotativas en los 668 individuos restantes. Los pesos de entrenamiento se recalcularon dentro de cada partición. La regla ganadora es la inversa de la raíz cuadrada del número de individuos por banda, normalizada a media uno. Se conservó la frecuencia original de la muestra de prueba.
- Se entrenó una cabeza de segmentación binaria de 64 unidades sobre seis capas congeladas de MobileNetV2, con 12 épocas y 46,528 píxeles muestreados en 727 imágenes. Cow Segmentation aportó 229 imágenes y Cow Weight Detect aportó 498. De esta última fuente se usó la unión de los polígonos y se descartaron 310 imágenes por separación de conjuntos y cinco por anotaciones inválidas o vacías. La intersección sobre unión media de la máscara fue 75.79 % en 40 imágenes de Cow Segmentation y 89.56 % en 187 de Cow Weight Detect. Estas cifras evalúan la máscara.
- Se reservaron las fuentes sin etiquetas de peso fiables para otras tareas. En particular, BMGF documenta peso volumétrico, Cow Weight Detect tiene discrepancias de clase y Nelore carece de imágenes asociadas. El [informe de auditoría](auditoria-datasets-y-linea-base.md) detalla los demás conjuntos y sus limitaciones.
- El codificador usa la foto y su reflejo horizontal a 224 × 224. La configuración elegida combina proyecciones espaciales de dos capas, características globales y la máscara suave de 28 × 28 en proporción 3:1:1. Un regresor Ridge de núcleo polinómico de grado 2, con regularización 0.08, estima el logaritmo del peso y limita la salida a 40–1,300 kg. La máscara actúa como una característica, sin rechazar de forma automática las fotografías con varios animales.
- Tras las exploraciones de desarrollo, la búsqueda final comparó 180 configuraciones. La puntuación combina un 75 % del acierto global con dos fotos y un 25 % del promedio de aciertos de las cuatro bandas. La variante elegida obtuvo 78.44 % global y 72.12 % entre bandas en validación. La variante espacial sola tuvo 78.59 % global y 71.15 % entre bandas. El efecto aislado de la segmentación sobre el pesaje sigue siendo incierto.
- El modelo exportado se ajustó únicamente con los 668 individuos de desarrollo. Se verificaron las predicciones del piloto y de la API con ambas versiones, una y dos fotos y un caso de cada colección.

## Reproducción local

La carpeta `model/field-bandas-v2/` contiene el modelo listo para inferencia. Para usarlo en el piloto, siga la [guía de inicio](../README.md). La API local puede cargar ese directorio con la misma variable de entorno. V1 es la opción predeterminada y la imagen de Railway actual empaqueta V1.

Para repetir el experimento desde la raíz del repositorio, use un entorno de Python 3.12. El script de preparación obtiene los tres archivos internos necesarios y reutiliza la caché de auditoría. Los artefactos generados se guardan en `data/field-bandas-v2/`, fuera de Git. El entrenamiento escribe una copia del modelo en el subdirectorio `field-bandas-v2/` de esa carpeta.

```sh
python -m pip install -r requirements.txt onnx==1.18.0 openpyxl==3.1.5
export OPENBLAS_NUM_THREADS=1
archivo="${FARMBOVI_ZIP:-data/Datasets_FarmBovi.zip}"
python scripts/prepare_v2.py "$archivo"
python scripts/train_mask.py
python scripts/encode_v2.py
python scripts/train_v2.py
python scripts/evaluate_v2.py "$archivo"
```

| Archivo local | Qué permite comprobar |
|---|---|
| `manifest.csv`, `cohort.json`, `exclusions.csv` | Asociaciones de imágenes, particiones y exclusiones |
| `training_weights.csv`, `validation.csv` | Factor individual y clasificación de configuraciones |
| `mask_metrics.json`, `development.json` | Segmentación, selección y las dos validaciones |
| `animal_cv.csv`, `source_cv.csv` | Predicciones fuera del pliegue de cada animal o colección |
| `test_predictions.csv`, `test_metrics.json` | Comparación final por individuo, fuente y banda |
