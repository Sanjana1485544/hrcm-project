"""Download Spark's Kafka and PostgreSQL connectors while the image is built, and check each file."""
import hashlib
import time
import urllib.request
from pathlib import Path

import pyspark

REPO = "https://repo1.maven.org/maven2/"
JARS = [
    "org/apache/spark/spark-sql-kafka-0-10_2.12/3.5.5/spark-sql-kafka-0-10_2.12-3.5.5.jar",
    "org/apache/spark/spark-token-provider-kafka-0-10_2.12/3.5.5/spark-token-provider-kafka-0-10_2.12-3.5.5.jar",
    "org/apache/kafka/kafka-clients/3.4.1/kafka-clients-3.4.1.jar",
    "org/apache/commons/commons-pool2/2.11.1/commons-pool2-2.11.1.jar",
    "org/postgresql/postgresql/42.7.4/postgresql-42.7.4.jar",
]


def get(url, tries=5):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read()
        except OSError as error:
            if attempt == tries - 1:
                raise SystemExit(f"Could not download {url}: {error}")
            time.sleep(2 ** attempt)


for path in JARS:
    data = get(REPO + path)
    expected = get(REPO + path + ".sha1").decode().split()[0]
    if hashlib.sha1(data).hexdigest() != expected:
        raise SystemExit(f"Checksum does not match for {path}")
    (Path(pyspark.__file__).parent / "jars" / Path(path).name).write_bytes(data)
    print("Added", Path(path).name)
