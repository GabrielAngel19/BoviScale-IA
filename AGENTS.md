# Flujo de trabajo de BoviScale IA

- El ingeniero Roberto solicita subir a GitHub cada entrenamiento del proyecto y los demás cambios que apruebe. Usa una rama `codex/` y abre un pull request en borrador hacia `main`. Si ya existe un PR para ese trabajo, actualízalo. Comparte el enlace y deja la fusión a revisión.
- Describe en español los cambios, cómo probarlos y sus límites. Para entrenamientos identifica el modelo base, la partición, el número de animales, los aciertos dentro de ±10 %, el error absoluto medio y la comparación con el modelo anterior. Distingue resultados con fotos, cinta y calibración local.
- Mantén privados los datos de cada rancho, fotos, CSV por animal, bases locales, ajustes de campo y claves de firma. Sube el código reproducible y resultados agregados. Revisa los archivos preparados antes de publicar.
- El apartado de Android es experimental. Cuando cambie la aplicación, actualiza el APK firmado de pruebas, su suma SHA-256 y las instrucciones de descarga. Las pruebas de un ganadero en el teléfono permanecen locales.
