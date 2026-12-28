FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
RUN pip install --no-cache-dir Flask==3.1.3 waitress==3.0.2 numpy==2.2.6
COPY model/regressor.npz model/encoder.onnx ./model/
COPY mobile/android/export_model.py ./mobile/android/
COPY mobile/android/notices/ONNXRuntime*.txt ./mobile/android/notices/
COPY equipo/build_campo.py ./equipo/
COPY equipo/campo/ ./equipo/campo/
RUN python -m equipo.build_campo
COPY equipo/service.py equipo/training.py equipo/panel.html equipo/panel.css equipo/panel.js ./equipo/
EXPOSE 8080
CMD ["python", "-m", "equipo.service"]
