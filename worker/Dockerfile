FROM python:3.11-slim

WORKDIR /app
COPY shared /app/shared
COPY worker /app/worker

RUN pip install --no-cache-dir -e /app/worker

CMD ["python", "-m", "drivbd_worker.queue_runner"]

