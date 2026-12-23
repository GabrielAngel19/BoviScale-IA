# Evaluación de BoviScale con dos fotografías

Se usaron 668 animales para desarrollo y 166 para prueba. Un acierto admite una diferencia de hasta ±10 % del peso registrado. La meta es acertar en al menos el 90 % de los animales.

Cada celda muestra aciertos sobre el total, porcentaje de aciertos y error absoluto medio. La última fila de cada tabla comparativa excluye la colección de destino también de la selección de parámetros de transferencia. Estas pruebas internas requieren validación en ranchos independientes.

## Solo fotos

| Evaluación | V2 | V3 | V4 |
|---|---:|---:|---:|
| Fuentes conocidas | 127/166 (76.51 %) · 29.95 kg | 128/166 (77.11 %) · 29.82 kg | 133/166 (80.12 %) · 28.38 kg |
| Origen excluido del ajuste | 16/166 (9.64 %) · 143.12 kg | 64/166 (38.55 %) · 65.48 kg | 76/166 (45.78 %) · 58.97 kg |
| Origen excluido del ajuste y la selección | 16/166 (9.64 %) · 143.12 kg | 49/166 (29.52 %) · 90.55 kg | 69/166 (41.57 %) · 60.00 kg |

## V4 en los 50 animales de prueba con perímetro registrado

CowDB documenta la medición manual. En CowDatabase2 se interpreta provisionalmente la columna `Chest heart` como perímetro torácico en centímetros.

| Evaluación | Solo fotos | Solo perímetro | Fotos y perímetro |
|---|---:|---:|---:|
| Fuentes conocidas | 40/50 (80.00 %) · 30.05 kg | 46/50 (92.00 %) · 23.90 kg | 46/50 (92.00 %) · 24.12 kg |
| Origen excluido del ajuste | 38/50 (76.00 %) · 35.66 kg | 46/50 (92.00 %) · 23.85 kg | 44/50 (88.00 %) · 25.23 kg |
| Origen excluido del ajuste y la selección | 38/50 (76.00 %) · 36.44 kg | 32/50 (64.00 %) · 45.48 kg | 32/50 (64.00 %) · 46.21 kg |

## V4 con calibración local, fotos y perímetro

Cada repetición parte de la exclusión del origen durante el ajuste y la selección. Se tomaron las referencias locales del desarrollo y se evaluó la misma reserva con perímetro en cinco repeticiones.

| Referencias por origen | Acierto medio | Rango observado | Error absoluto medio |
|---:|---:|---:|---:|
| 5 | 84.4 % | 82–88 % | 28.94 kg |
| 10 | 86.8 % | 84–90 % | 26.22 kg |
| 20 | 86.0 % | 84–88 % | 26.75 kg |
| 30 | 87.6 % | 86–90 % | 26.24 kg |

## Reproducción

Tras ejecutar las evaluaciones de [V2](../field-bandas-v2.md), [V3](../field-bandas-v3.md) y [V4](../field-bandas-v4.md), ejecute `python scripts/export_results.py` desde la raíz del proyecto. El script verifica las tablas locales y regenera este resumen sin publicar los registros individuales.
