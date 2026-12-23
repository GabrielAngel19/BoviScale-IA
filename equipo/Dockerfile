FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
RUN pip install --no-cache-dir Flask==3.1.3 waitress==3.0.2 numpy==2.2.6
COPY model/regressor.npz ./model/
COPY equipo/service.py equipo/training.py equipo/panel.html equipo/panel.css equipo/panel.js ./equipo/
EXPOSE 8080
CMD ["python", "-m", "equipo.service"]
