FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SAFEWALK_HOST=0.0.0.0 \
    SAFEWALK_PORT=5000 \
    YOLO_CONFIG_DIR=/app/outputs/ultralytics

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /app/data/models /app/data/videos/uploads /app/outputs \
    && cp /app/yolov8n.pt /app/data/models/yolov8n.pt

EXPOSE 5000
CMD ["python", "app.py"]
