from datetime import date
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from analytics import query_names

from .models import Billing, ClaimPrediction, InsuranceClaim, MedicalProvider, Patient


def make_patient():
    return Patient.objects.create(name="Test Person", age=40, gender="Female", address="1 Sample Street",
                                  phone_number="+910000000001", email="test@example.com")


class SeededDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_data", stdout=StringIO())
        call_command("run_ml", stdout=StringIO())

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(get_user_model().objects.create_user("tester"))

    def test_expected_rows(self):
        self.assertEqual(Patient.objects.count(), 1200)
        self.assertEqual(InsuranceClaim.objects.count(), 1500)
        self.assertEqual(ClaimPrediction.objects.count(), 1500)
        self.assertEqual(Billing.objects.filter(is_flagged=True).count(), 45)

    def test_new_row_after_seeding_gets_a_free_id(self):
        self.assertGreater(MedicalProvider.objects.create(name="New", specialization="ENT").pk, 60)

    def test_every_analytics_query_returns_rows(self):
        for name in query_names():
            with self.subTest(name):
                response = self.client.get(f"/api/analytics/{name}/")
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["rows"])

    def test_unknown_query_is_404(self):
        self.assertEqual(self.client.get("/api/analytics/nope/").status_code, 404)

    def test_all_collections_load(self):
        for url in self.client.get("/api/").json().values():
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 200)


class ApiRuleTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_login_is_required(self):
        self.assertEqual(self.client.get("/api/patients/").status_code, 401)
        self.assertEqual(self.client.get("/api/analytics/").status_code, 401)

    def test_payment_cannot_exceed_bill(self):
        self.client.force_authenticate(get_user_model().objects.create_user("tester"))
        body = {"patient": make_patient().id, "bill_date": "2026-01-01", "total_amount": "100", "amount_paid": "150"}
        self.assertEqual(self.client.post("/api/billing/", body).status_code, 400)
        body["amount_paid"] = "50"
        self.assertEqual(self.client.post("/api/billing/", body).status_code, 201)


class KafkaSignalTests(TestCase):
    def create_claim(self):
        with self.captureOnCommitCallbacks(execute=True):
            return InsuranceClaim.objects.create(
                patient=make_patient(), provider="Insurer A", policy_number="P1", claim_amount=1000,
                claim_date=date(2026, 1, 1))

    @override_settings(KAFKA_CONFIG={"enabled": False})
    def test_disabled_by_default(self):
        with patch("kafka_streaming.signals.send_safely") as send:
            self.create_claim()
        send.assert_not_called()

    @override_settings(KAFKA_CONFIG={"enabled": True, "topic": "t", "bootstrap_servers": "x"})
    def test_events_carry_no_contact_details(self):
        with patch("kafka_streaming.signals.send_safely") as send:
            claim = self.create_claim()
        events = {call.args[0]["event_type"]: call.args[0]["data"] for call in send.call_args_list}
        self.assertEqual(events["insurance_claim.created"]["claim_id"], claim.id)
        self.assertEqual(set(events["patient.created"]), {"patient_id", "age", "gender"})
