"""Train the claim approval model with Spark MLlib.

spark-submit spark_jobs/train_claims_model.py insurance_claims.csv models/claims_lr
"""
import sys

from pyspark.ml import Pipeline
from pyspark.ml.classification import LogisticRegression
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.ml.feature import OneHotEncoder, StringIndexer, VectorAssembler
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

SCHEMA = ("claim_amount DOUBLE, patient_age INT, has_pre_auth INT, "
          "hospital_type STRING, approved INT, provider STRING")
CATEGORICAL = ["hospital_type", "provider"]


def main(csv_path, model_path):
    spark = SparkSession.builder.appName("hrcm-train-claims").getOrCreate()
    data = (spark.read.csv(csv_path, header=True, schema=SCHEMA)
            .withColumn("log_claim_amount", F.log1p("claim_amount")))
    train, test = data.randomSplit([0.75, 0.25], seed=42)
    indexed = [f"{c}_index" for c in CATEGORICAL]
    encoded = [f"{c}_vector" for c in CATEGORICAL]
    model = Pipeline(stages=[
        StringIndexer(inputCols=CATEGORICAL, outputCols=indexed, handleInvalid="keep"),
        OneHotEncoder(inputCols=indexed, outputCols=encoded),
        VectorAssembler(inputCols=["log_claim_amount", "patient_age", "has_pre_auth", *encoded],
                        outputCol="features"),
        LogisticRegression(labelCol="approved", featuresCol="features", regParam=0.01),
    ]).fit(train)
    auc = BinaryClassificationEvaluator(labelCol="approved").evaluate(model.transform(test))
    print(f"MLlib held-out ROC AUC: {auc:.3f}")
    model.write().overwrite().save(model_path)
    spark.stop()


if __name__ == "__main__":
    main(*sys.argv[1:3])
