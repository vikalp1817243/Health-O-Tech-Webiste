# Deployment Dockerfile for Health-O-Tech Hybrid AI Chatbot (CPU-friendly)
FROM python:3.12-slim

WORKDIR /app

# Install optional Tesseract OCR for scanned PDFs cleanly (comment out to shrink image)
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

ENV AI_ENGINE=local
ENV RERANKER_ENABLED=true
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
