FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY templates templates
COPY static static
RUN useradd -m app
USER app
# Hazır dosyaların listesi bellekte tutulur, bu yüzden tek işlem olmalı.
CMD ["sh", "-c", "exec gunicorn app:app --workers 1 --threads 8 --timeout 300 --bind 0.0.0.0:${PORT:-8080}"]
