FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
COPY requirements.lock.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.lock.txt && pip check
COPY app app
COPY scripts scripts
COPY data data
COPY models.lock.json .
COPY artifacts/evaluation.json artifacts/evaluation.json
RUN python -m scripts.prepare_models embedding && python -m scripts.prepare_models embedding --verify-only && useradd -m -u 10001 opslens && chown -R opslens:opslens /app
USER opslens
EXPOSE 10000
CMD ["sh","-c","exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --no-access-log"]
