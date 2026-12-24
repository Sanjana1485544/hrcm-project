#!/bin/bash
# Stop Kafka's relay and Spark at the worst moments, make them repeat work, and check that every
# event is stored once. Needs: docker compose --profile streaming up -d --build
set -euo pipefail
sql() { docker compose exec -T db psql -U hrcm -d hrcm -tAc "$1"; }
stored() { sql "SELECT COUNT(*) FROM medical_records_claimprediction WHERE source = 'spark'"; }
wait_for() {
  for _ in $(seq 60); do
    count=$(stored); echo "Predictions stored: $count of $1"
    if [ "$count" -ge "$1" ]; then return; fi
    sleep 3
  done
  echo "Gave up waiting"; exit 1
}

start=$(stored)
echo "1. Normal run: 20 claims"
docker compose exec -T web python manage.py publish_events --limit 20
wait_for $((start + 20))

echo "2. Kill the relay and Spark"
docker compose kill relay spark
echo "3. Save 40 more claim events while both are down"
docker compose exec -T web python manage.py publish_events --limit 40
echo "4. Pretend the relay died before marking anything as sent, and wipe Spark's checkpoint"
sql "UPDATE kafka_streaming_outboxevent SET published_at = NULL"
docker compose run --rm --no-deps -T spark rm -rf /models/checkpoints

echo "5. Restart. Every old event is now sent again and read again."
docker compose start relay spark
wait_for $((start + 60))
sleep 15  # give repeats time to do damage, if they can

total=$(stored)
waiting=$(sql "SELECT COUNT(*) FROM kafka_streaming_outboxevent WHERE published_at IS NULL")
in_kafka=$(docker compose exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server localhost:29092 --topic rcm-topic | awk -F: '{s += $3} END {print s}')
echo "Messages in Kafka, with repeats: $in_kafka"
echo "Predictions stored: $total, expected $((start + 60)). Events still waiting: $waiting"
docker compose logs spark | grep -E "batch [0-9]+:" || true
[ "$total" -eq $((start + 60)) ] && [ "$waiting" -eq 0 ] && echo "PASSED: nothing lost, nothing stored twice"
