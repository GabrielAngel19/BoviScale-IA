FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPENBLAS_NUM_THREADS=1 \
    BOVISCALE_HOST=0.0.0.0 \
    PORT=8080

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY remote_api.py inference.py vision.py weight_lab.py yolo_cow_cropper.py ./
COPY model/ ./model/

USER 10001:10001
EXPOSE 8080
CMD ["python", "remote_api.py"]

