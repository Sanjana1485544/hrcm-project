FROM python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pyspark==3.5.5 "numpy<2" "pandas<2.3" setuptools "psycopg2-binary>=2.9,<3"
WORKDIR /app
# Connectors are part of the image, so starting a container needs no downloads.
COPY spark_jobs/fetch_jars.py /tmp/
RUN python /tmp/fetch_jars.py
COPY spark_jobs spark_jobs
COPY insurance_claims.csv .
CMD ["sh", "-c", "[ -d \"$MODEL_PATH\" ] || spark-submit spark_jobs/train_claims_model.py insurance_claims.csv \"$MODEL_PATH\"; exec spark-submit spark_jobs/streaming_job.py"]
