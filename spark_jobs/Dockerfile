FROM python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pyspark==3.5.5 "numpy<2" setuptools
WORKDIR /app
COPY spark_jobs spark_jobs
COPY insurance_claims.csv .
CMD ["sh", "-c", "[ -d \"$MODEL_PATH\" ] || spark-submit spark_jobs/train_claims_model.py insurance_claims.csv \"$MODEL_PATH\"; exec spark-submit --packages org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.5,org.postgresql:postgresql:42.7.4 spark_jobs/streaming_job.py"]
