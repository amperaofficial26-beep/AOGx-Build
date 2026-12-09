FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    AOGI_ALLOW_LOCAL_SANDBOX=0

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git nodejs npm util-linux \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /app/data && chmod 700 /app/data

EXPOSE 8000
CMD ["uvicorn", "aogx_build.main:app", "--host", "0.0.0.0", "--port", "8000"]
