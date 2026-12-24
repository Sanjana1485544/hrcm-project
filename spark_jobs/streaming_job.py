"""Consume claim events from Kafka, score them with MLlib, append predictions to PostgreSQL.

Delivery is at least once: after a crash a claim may be scored twice. Each score is a
separate timestamped row, so readers should use the newest one per claim.
"""
import os

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

EVENT_SCHEMA = ("event_type STRING, event_time STRING, data STRUCT<claim_id: BIGINT, claim_amount: DOUBLE, "
                "patient_age: INT, has_pre_auth: INT, hospital_type: STRING, provider: STRING>")

JDBC_URL = "jdbc:postgresql://{}:{}/{}".format(
    os.environ.get("POSTGRES_HOST", "localhost"), os.environ.get("POSTGRES_PORT", "5432"),
    os.environ.get("POSTGRES_DB", "hrcm"))


def write_predictions(batch, batch_id):
    batch.persist()
    count = batch.count()
    if count:
        (batch.write.format("jdbc").mode("append")
         .option("url", JDBC_URL)
         .option("driver", "org.postgresql.Driver")
         .option("dbtable", "medical_records_claimprediction")
         .option("user", os.environ.get("POSTGRES_USER", "hrcm"))
         .option("password", os.environ["POSTGRES_PASSWORD"])
         .save())
    print(f"batch {batch_id}: stored {count} predictions", flush=True)
    batch.unpersist()


def main():
    spark = SparkSession.builder.appName("hrcm-claim-scoring").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    model = PipelineModel.load(os.environ.get("MODEL_PATH", "models/claims_lr"))
    raw = (spark.readStream.format("kafka")
           .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"))
           .option("subscribe", os.environ.get("KAFKA_TOPIC", "rcm-topic"))
           .option("startingOffsets", "earliest")
           .load())
    claims = (raw.select(F.from_json(F.col("value").cast("string"), EVENT_SCHEMA).alias("event"))
              .where(F.col("event.event_type").startswith("insurance_claim."))
              .select("event.data.*")
              .dropna(subset=["claim_id", "claim_amount", "patient_age", "has_pre_auth"])
              .withColumn("log_claim_amount", F.log1p("claim_amount")))
    scored = (model.transform(claims)
              .withColumn("approval_probability", vector_to_array("probability")[1])
              .select("claim_id", F.lit("spark").alias("source"), "approval_probability",
                      (F.col("approval_probability") >= 0.5).alias("predicted_approved"),
                      F.current_timestamp().alias("scored_at")))
    (scored.writeStream.foreachBatch(write_predictions)
     .option("checkpointLocation", os.environ.get("CHECKPOINT_PATH", "models/checkpoints/claims"))
     .trigger(processingTime="5 seconds")
     .start()
     .awaitTermination())


if __name__ == "__main__":
    main()
