from datetime import date
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from medical_records.models import InsuranceClaim, Patient

from .models import OutboxEvent
from .relay import relay_batch

ON = override_settings(KAFKA_CONFIG={"enabled": True, "topic": "t", "bootstrap_servers": "x"})


def make_claim():
    patient = Patient.objects.create(name="Test Person", age=40, gender="Female", address="1 Sample Street",
                                     phone_number="+910000000001", email="test@example.com")
    return InsuranceClaim.objects.create(patient=patient, provider="Insurer A", policy_number="P1", claim_amount=1000,
                                         claim_date=date(2026, 1, 1))


class OutboxTests(TestCase):
    @override_settings(KAFKA_CONFIG={"enabled": False})
    def test_off_by_default(self):
        make_claim()
        self.assertEqual(OutboxEvent.objects.count(), 0)

    @ON
    def test_event_is_saved_with_the_record_and_has_no_contact_details(self):
        claim = make_claim()
        events = {e.event_type: e for e in OutboxEvent.objects.all()}
        self.assertEqual(events["insurance_claim.created"].payload["data"]["claim_id"], claim.id)
        self.assertEqual(set(events["patient.created"].payload["data"]), {"patient_id", "age", "gender"})
        self.assertEqual(events["patient.created"].payload["event_id"], str(events["patient.created"].event_id))

    @ON
    def test_refused_request_leaves_no_event(self):
        client = APIClient(raise_request_exception=False)
        client.force_authenticate(get_user_model().objects.create_superuser("root"))
        body = {"name": "A", "age": 30, "gender": "Male", "address": "x", "email": "a@example.com"}
        with patch("medical_records.serializers.serializers.ModelSerializer.data", property(lambda s: 1 / 0)):
            self.assertEqual(client.post("/api/patients/", body, format="json").status_code, 500)
        self.assertEqual((Patient.objects.count(), OutboxEvent.objects.count()), (0, 0))

    @ON
    def test_relay_marks_events_only_after_kafka_has_them(self):
        make_claim()
        broken = MagicMock()
        broken.send.return_value.get.side_effect = RuntimeError("Kafka is down")
        with patch("kafka_streaming.relay.get_producer", return_value=broken), self.assertRaises(RuntimeError):
            relay_batch()
        self.assertEqual(OutboxEvent.objects.filter(published_at__isnull=True).count(), 2)

        working = MagicMock()
        with patch("kafka_streaming.relay.get_producer", return_value=working):
            self.assertEqual([relay_batch(), relay_batch()], [2, 0])
        self.assertEqual(working.send.call_count, 2)
        self.assertFalse(OutboxEvent.objects.filter(published_at__isnull=True).exists())
