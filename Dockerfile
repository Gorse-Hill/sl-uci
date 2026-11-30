FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn
COPY . .
ENV SLUCI_DATA=/data SLUCI_DEMO=1
VOLUME /data
EXPOSE 8000
# A single worker with threads keeps the prototype's in-process rate limiter and nonce handling consistent.
CMD ["gunicorn", "--workers", "1", "--threads", "8", "--bind", "0.0.0.0:8000", "wsgi:app"]
