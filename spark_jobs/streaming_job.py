"""Consume claim events from Kafka, score them with MLlib and save predictions in PostgreSQL.

Kafka and Spark both deliver at least once, so the same event can arrive again after a crash.
Each prediction carries its event's id, and the database keeps only the first. The result is
the same as if every event had arrived exactly once.
"""
import os

import psycopg2
from psycopg2.extras import execute_values
from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

EVENT_SCHEMA = ("event_id STRING, event_type STRING, event_time STRING, data STRUCT<claim_id: BIGINT, "
                "claim_amount: DOUBLE, patient_age: INT, has_pre_auth: INT, hospital_type: STRING, provider: STRING>")
SAVE = """
INSERT INTO medical_records_claimprediction
    (claim_id, source, approval_probability, predicted_approved, scored_at, event_id)
VALUES %s ON CONFLICT (event_id) DO NOTHING
"""


def connect():
    return psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"), port=os.environ.get("POSTGRES_PORT", "5432"),
        dbname=os.environ.get("POSTGRES_DB", "hrcm"), user=os.environ.get("POSTGRES_USER", "hrcm"),
        password=os.environ["POSTGRES_PASSWORD"])


def write_predictions(batch, batch_id):
    # Safe to collect: maxOffsetsPerTrigger keeps every batch small.
    rows = [(r.claim_id, "spark", r.approval_probability, r.approval_probability >= 0.5, r.event_id) for r in batch.collect()]
    if not rows:
        return
    connection = connect()
    try:
        with connection, connection.cursor() as cursor:  # one transaction for the whole batch
            execute_values(cursor, SAVE, rows, template="(%s, %s, %s, %s, now(), %s::uuid)", page_size=len(rows))
            print(f"batch {batch_id}: {len(rows)} events, {cursor.rowcount} new predictions", flush=True)
    finally:
        connection.close()


def main():
    spark = SparkSession.builder.appName("hrcm-claim-scoring").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    model = PipelineModel.load(os.environ.get("MODEL_PATH", "models/claims_lr"))
    raw = (spark.readStream.format("kafka")
           .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"))
           .option("subscribe", os.environ.get("KAFKA_TOPIC", "rcm-topic"))
           .option("startingOffsets", "earliest")
           .option("maxOffsetsPerTrigger", 5000)
           .load())
    claims = (raw.select(F.from_json(F.col("value").cast("string"), EVENT_SCHEMA).alias("event"))
              .where(F.col("event.event_type").startswith("insurance_claim."))
              .select("event.event_id", "event.data.*")
              .dropna(subset=["event_id", "claim_id", "claim_amount", "patient_age", "has_pre_auth"])
              .withColumn("log_claim_amount", F.log1p("claim_amount")))
    scored = (model.transform(claims)
              .select("event_id", "claim_id", vector_to_array("probability")[1].alias("approval_probability")))
    (scored.writeStream.foreachBatch(write_predictions)
     .option("checkpointLocation", os.environ.get("CHECKPOINT_PATH", "models/checkpoints/claims"))
     .trigger(processingTime="2 seconds")
     .start()
     .awaitTermination())


if __name__ == "__main__":
    main()
