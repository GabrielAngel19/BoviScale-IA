# BoviScale IA · field-bandas-v4

Tras clonar el repositorio, [restaura y verifica los pesos](../README.md#preparar-los-pesos-de-escritorio-de-v3-y-v4) con `python3 model/parts/restaurar.py` desde la raíz antes de usar esta versión.


**21 de diciembre de 2026 · Versión experimental para el piloto local**

V4 acertó dentro de ±10 % del peso registrado en **69 de 166 bovinos (41.57 %)** usando dos fotos y excluyendo la colección de origen del ajuste y la selección de parámetros. [V3](field-bandas-v3.md) acertó en 49 (29.52 %). El error absoluto medio bajó de 90.55 a 60.00 kg.

En las colecciones conocidas, las fotos y el perímetro torácico registrado dieron **46 aciertos de 50 (92 %)**. Al excluir el origen, el resultado cayó a **32 de 50 (64 %)**. La simulación de calibración con 30 referencias locales por origen elevó el promedio a **87.6 %**. La principal contribución en esta modalidad procede de la medida física. Todavía falta demostrar la meta en ranchos independientes.

## Pruebas con dos fotos

Se mantuvieron los 668 animales de desarrollo y 166 reservados de [V2](field-bandas-v2.md). Ambas vistas de cada individuo se mantuvieron juntas. Se promedian las estimaciones en kg y se redondea a 0.1 kg. Cuenta como acierto una diferencia absoluta de hasta 10 % del peso registrado. Por ejemplo, 360 a 440 kg para un animal de 400 kg.

| Escenario | V3 solo fotos | V4 solo fotos | Error absoluto medio de V4 | Aciertos adicionales de V4 |
|---|---:|---:|---:|---:|
| Origen excluido también de la selección de parámetros | 49/166 (29.52 %) | 69/166 (41.57 %) | 60.00 kg | 20 |
| Origen excluido del ajuste, parámetros fijos elegidos con las cuatro fuentes | 64/166 (38.55 %) | 76/166 (45.78 %) | 58.97 kg | 12 |
| Fuentes conocidas, modelos exportados | 128/166 (77.11 %) | 133/166 (80.12 %) | 28.38 kg | 5 |

La primera fila es la referencia más exigente. Para cada una de las cuatro colecciones, se excluyeron todos sus animales al seleccionar la regularización y ajustar el modelo que predijo sus casos reservados. V4 recuperó 35 aciertos y perdió 15 frente a V3. Faltaron 81 aciertos para llegar a 150/166. En fuentes conocidas faltaron 17. Con la primera foto únicamente, V4 logró 65/166 y 128/166 respectivamente.

La segunda fila permite elegir hiperparámetros con animales de desarrollo de la colección de destino. La tercera usa los modelos publicados en este repositorio. El diseño de V4 se exploró en las cuatro colecciones de desarrollo y los 166 animales de comparación ya se habían evaluado en versiones previas. Las diferencias entre fuentes incluyen raza, rango de peso, fondo, cámara y protocolo. Se carece de identificadores de rancho uniformes. Esta simulación interna debe complementarse con una prueba prospectiva por rancho. Véase la [auditoría de las fuentes](auditoria-datasets-y-linea-base.md).

### Dónde persisten los errores

| Origen excluido de ajuste y selección | V3 | V4 | V4 dentro de ±10 % | Error absoluto medio | Sesgo medio |
|---|---:|---:|---:|---:|---:|
| CID | 13/102 | 30/102 | 29.41 % | 48.3 kg | +8.0 kg |
| CowDB | 17/31 | 19/31 | 61.29 % | 41.8 kg | +18.9 kg |
| CowDatabase2 | 18/19 | 19/19 | 100 % | 27.7 kg | +0.1 kg |
| Multi-View Cow | 1/14 | 1/14 | 7.14 % | 229.1 kg | +124.1 kg |

Con el mismo peso para cada colección la tasa fue de 49.46 %. CID aportó 17 de los 20 aciertos netos adicionales. En Multi-View Cow hay oclusiones, ángulos difíciles y etiquetas sin trazabilidad individual de báscula. En CowDatabase2 los pesos se concentran en una banda estrecha y hay pocos casos.

| Peso registrado | V3 | V4 | Error absoluto medio de V4 |
|---|---:|---:|---:|
| Menos de 300 kg | 6/99 | 27/99 | 61.7 kg |
| 300 a menos de 500 kg | 19/39 | 21/39 | 50.8 kg |
| 500 a 650 kg | 23/25 | 19/25 | 52.4 kg |
| Más de 650 kg | 1/3 | 2/3 | 188.5 kg |

Hubo un retroceso de cuatro aciertos entre 500 y 650 kg. Tres observaciones por encima de 650 kg son insuficientes para caracterizar el error en animales pesados.

## Medidas físicas y límites de la evidencia

| Medida | Desarrollo | Reserva | Error absoluto medio visual en fuentes conocidas |
|---|---:|---:|---:|
| Altura | 610 | 152 | 2.85 cm |
| Perímetro torácico | 199 | 50 | 5.13 cm |

- CID aporta `height_in_inch`, convertido a cm con el factor 2.54. La definición de altura puede diferir de la altura a la cruz. En desarrollo la mediana fue de 118.87 cm para 240 kg en CID y 120 cm para 450 kg en CowDB. La altura por sí sola no distingue esos grupos.
- CowDB aporta `withers height` y `heart girth`. Su documentación describe mediciones manuales en centímetros el día de captura. La reserva contiene 31 animales de esta fuente con perímetro.
- CowDatabase2 aporta `Withers height` y `Chest heart`. Se interpreta provisionalmente esta última columna como perímetro torácico en cm. El encabezado y la documentación no confirman la equivalencia anatómica ni la unidad. Sus valores son compatibles con esa lectura. Los 19 casos de esta fuente se reportan por separado.
- Multi-View Cow solo aporta peso. Se conservaron todos sus casos para la evaluación visual. Los campos ausentes de dimensiones se excluyen de sus respectivos ajustes.

El tamaño visual se aprende de ejemplos con dimensiones registradas. Una foto sin una referencia de escala conocida no determina por sí sola la dimensión en centímetros. Si alguna vista carece de ejemplos medidos suficientemente próximos, se omite esa dimensión. En la prueba de origen excluido se omitieron todas las alturas y perímetros visuales, y se produjo una estimación de peso para cada animal. Los errores de 2.85 y 5.13 cm solo describen las fuentes conocidas. Nunca se introduce un perímetro estimado por el modelo como lectura de cinta.

### Efecto de la cinta en los mismos 50 casos

| Escenario | Solo fotos V4 | Solo perímetro | Fotos y perímetro V4 | Error absoluto medio con ambos |
|---|---:|---:|---:|---:|
| Origen excluido también de la selección | 38/50 | 32/50 | 32/50 (64 %) | 46.21 kg |
| Origen excluido del ajuste, parámetros fijos | 38/50 | 46/50 | 44/50 (88 %) | 25.23 kg |
| Fuentes conocidas | 40/50 | 46/50 | 46/50 (92 %) | 24.12 kg |

En fuentes conocidas hubo 27/31 aciertos con perímetro manual en CowDB (87.10 %) y 19/19 con la columna provisional de CowDatabase2. El intervalo descriptivo de Wilson del 95 % para 46/50 es 81.16–96.85 %, suponiendo independencia entre animales. Desplazar todas las lecturas 5 cm hacia abajo o arriba reduce el acierto a 82 % y 78 % respectivamente. El modelo de control que usa solo perímetro obtuvo un error medio de 23.90 kg, frente a 24.12 kg al añadir fotos.

Al excluir cada origen también de la selección, solo queda una colección con perímetros para estimar el exponente. Los intervalos de desarrollo de esas dos colecciones ni siquiera se solapan (153–203 y 205–230 cm). Al omitir CowDB se eligió 1.75 y se acertó en 27/31. Al omitir CowDatabase2 se eligió 2.5 y se acertó en 5/19, con un sesgo de +79.7 kg. **En un origen desconocido, proporcionar un perímetro puede empeorar la estimación.** Conviene comprobar ambas modalidades con báscula antes de adoptar una.

## Calibración por rancho

Se ajustó un factor multiplicativo calculado como la mediana del logaritmo de la razón entre peso de báscula y estimación, seguida de la exponencial. Se aplicó exclusivamente al modo con cinta. Cada repetición parte del modelo que excluyó el origen de la selección y del ajuste. Los animales locales de referencia proceden de desarrollo y se evalúan los mismos 50 animales reservados. Se realizaron cinco selecciones aleatorias con semillas 20261221–20261225. El rango entre selecciones no es un intervalo de confianza.

| Referencias por origen | Solo perímetro calibrado | Fotos y perímetro calibrados | Rango entre repeticiones | Error absoluto medio con ambos |
|---:|---:|---:|---:|---:|
| 5 | 85.6 % | 84.4 % | 82–88 % | 28.94 kg |
| 10 | 88.0 % | 86.8 % | 84–90 % | 26.22 kg |
| 20 | 87.6 % | 86.0 % | 84–88 % | 26.75 kg |
| 30 | 88.0 % | 87.6 % | 86–90 % | 26.24 kg |

Este control permite atribuir gran parte de la mejora a la referencia física y la calibración local. Las fotos siguen siendo útiles cuando no se dispone de cinta. En estos 50 casos no se ha demostrado un beneficio adicional de las fotos una vez conocido el perímetro.

### Cómo probarlo en campo

1. Inicie [el piloto con V4](../README.md#probar-field-bandas-v4-con-fotos-y-cinta-opcional). Seleccione `field-bandas-v4` para la captura. Use el mismo nombre de rancho y un arete único por bovino. Tome dos fotos de cuerpo completo, una de cada costado.
2. Para probar solo fotos, deje vacío el campo de perímetro. Para probar la modalidad asistida, rodee el tórax detrás de las patas delanteras con una cinta nivelada, sin comprimir, y registre centímetros. El entrenamiento abarca 153–230 cm. Entre 70 y 300 cm el piloto acepta la lectura y advierte si implica extrapolar.
3. Registre el peso de báscula del mismo día y elija la modalidad en el historial. Las dimensiones visuales y el valor leído con cinta aparecen en columnas distintas de la exportación. Evite introducir una estimación visual en el campo de la cinta.
4. Para calibrar, exporte el CSV con las referencias del rancho antes de incorporar los animales de prueba. El script toma la referencia válida más reciente por arete, con dos fotos, cinta y báscula del mismo día en la versión general. El mínimo operativo son cinco referencias. Conviene representar los distintos rangos de peso. El archivo CSV basta para el ajuste, sin conservar las fotos.
5. Desde la raíz del repositorio, sustituya el nombre del rancho y la ruta de su CSV en el siguiente ejemplo. Use una carpeta nueva para cada calibración.

```sh
export OPENBLAS_NUM_THREADS=1
python scripts/calibrate_v4.py data/pesajes-piloto.csv --ranch "Rancho A" --output data/field-bandas-v4-r01
BOVISCALE_MODEL_DIR=data/field-bandas-v4-r01 python pilot.py
```

Seleccione la versión calibrada solo para ese rancho y mida el error en **otros animales**. La versión cargada se aplica a todas las capturas que la seleccionen. Cambiar el nombre del rancho en el formulario no sustituye el modelo. El ajuste se guarda en una carpeta nueva, sin modificar la versión general. Mantenga el CSV y las copias locales fuera de Git.

Para la validación siguiente, reserve varios ranchos completos antes de cualquier ajuste. Registre foto, perímetro y peso para el mismo animal y día. Compare cada modalidad en los mismos individuos y separe las referencias locales de los casos evaluados. Priorice la banda de 500–650 kg, los extremos de peso y escenarios con oclusiones. Compruebe la unidad y el significado de `Chest heart` antes de usar esa fuente como validación de cinta manual.

## API y entrenamiento

La [API local](../README.md) usa el mismo directorio de modelo y autenticación de V3. Con V4, `POST /api/predict` acepta `images` con una o dos fotos en Base64 y el campo opcional `girth_cm`. La respuesta incluye `estimated_weight_kg`, `mode`, `estimated_height_cm` y `estimated_girth_cm`. Las dos dimensiones visuales pueden ser `null`. Con medida manual se añade `girth_outside_training_range`. V1–V3 conservan el contrato anterior y rechazan la cinta. El despliegue predeterminado de Railway se mantiene en V1.

V4 reutiliza los codificadores congelados de [V3](field-bandas-v3.md), incluida la [conversión ONNX de DINOv2](licenses/DINOv2-NOTICE.md). El entrenamiento cambia los regresores y aprende relaciones con medidas físicas.

- Para fotos parecidas a los ejemplos de entrenamiento, el núcleo cuadrático combina un 60 % del producto escalar de V2 y un 40 % del de los perfiles espaciales de DINOv2. Se estima por separado el logaritmo del peso, la altura y el perímetro. Las dimensiones se filtran con las cinco fotos vecinas medidas y la distancia relativa de V3. Se mantienen ambas vistas de cada animal fuera del cálculo de su propia escala.
- Al superar el umbral de distancia de 3 se activa la regresión robusta sobre los rasgos del cuerpo segmentado y el descriptor global de DINOv2. Usa pesos inversos a la frecuencia de la banda de peso, cuatro ajustes con pérdida de Huber de umbral 0.25 en log kg y penalización proporcional al número de fotos. Se elige la menor media de errores absolutos dando el mismo peso a cada origen. El modelo general eligió 0.005 por imagen.
- Con cinta se estima `log(kg) = p × log(perímetro en cm) + residuo visual`. El exponente general elegido fue 1.8. El residuo incluye un intercepto y una regresión sobre las imágenes de animales con perímetro conocido. El control usa el mismo exponente y el intercepto medio de entrenamiento sin la corrección visual. La salida por foto se limita a 40–1,300 kg.
- Se evaluó también recentrar y atenuar el fondo antes de una segunda extracción de DINOv2. En un ensayo de desarrollo con regularización fija, añadir ese recorte dio 286/668 aciertos frente a 285/668 y aumentó el error de 64.93 a 65.38 kg. La versión publicada prescinde de la segunda extracción.

### Reproducción desde la raíz del repositorio

Use Python 3.12 con las dependencias de [V2](field-bandas-v2.md#reproducción-local) y los datos y resultados de [V3](field-bandas-v3.md#reproducir-la-evaluación). Se reutilizan sus representaciones congeladas y las tres tablas de predicciones de V3 para el emparejamiento. La carpeta `model/field-bandas-v4/` incluye la versión que se puede ejecutar directamente, de unos 184 MiB.

```sh
export OPENBLAS_NUM_THREADS=1
archivo="${FARMBOVI_ZIP:-data/Datasets_FarmBovi.zip}"
python scripts/prepare_v4.py "$archivo"
python scripts/train_v4.py
python scripts/evaluate_v4.py
python scripts/evaluate_local_v4.py
python scripts/check_v4.py "$archivo"
python -m unittest discover -s tests -v
node --check pilot_web/pilot.js
```

El ensayo opcional de recorte se reproduce con `python scripts/encode_v4.py`. La exportación de entrenamiento se guarda en `data/field-bandas-v4/field-bandas-v4/`. Se comprobó que dos entrenamientos generaron los mismos archivos y que las 332 fotos originales, incluidas las 100 con perímetro asociado, reproducen las predicciones desde la caché. También se verificaron el piloto y la API en 12 casos cada uno y el ajuste desde un CSV de prueba en una base temporal.

| Archivo en `data/field-bandas-v4/` | Contenido |
|---|---|
| `measurements.csv`, `development.json` | Medidas, procedencia, partición y huellas de integridad |
| `validation_girth.csv`, `validation_transfer.csv` | Selección de exponente y regularización |
| `test_metrics.json`, `*_predictions.csv`, `*_dimensions.csv` | Resultados de peso y tamaño por caso, fuente y modalidad, sensibilidad a la cinta |
| `calibration.csv`, `calibration.json`, `references.csv` | Efecto del ajuste por origen y referencias de cada repetición |
| `crop_comparison.csv` | Comparación opcional del recorte |
