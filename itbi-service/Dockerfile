# Serviço ITBI — Toledo/PR: API + worker + Chromium (Playwright) + OCR (Tesseract português)
FROM mcr.microsoft.com/playwright/python:v1.63.0-noble
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 DATA_DIR=/data TZ=America/Sao_Paulo
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-por poppler-utils tzdata \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app
RUN useradd -m itbi && mkdir -p /data && chown itbi /data
USER itbi
EXPOSE 8080
# 1 processo (o worker roda junto, em segundo plano) com várias threads para a API
CMD ["sh", "-c", "gunicorn -w 1 --threads 8 --timeout 120 -b 0.0.0.0:${PORT:-8080} app.main:app"]
