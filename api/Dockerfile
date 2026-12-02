FROM python:3.11-slim

WORKDIR /app
COPY shared /app/shared
COPY api /app/api

RUN pip install --no-cache-dir -e /app/api

EXPOSE 8000
CMD ["uvicorn", "drivbd_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

