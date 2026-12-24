import json
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from django.conf import settings
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from analytics import query_names

from .models import Appointment, Billing, ClaimPrediction, InsuranceClaim, MedicalProvider, Patient, Payment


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
        self.client.force_authenticate(get_user_model().objects.create_superuser("tester"))

    def test_expected_rows(self):
        self.assertEqual(Patient.objects.count(), 1200)
        self.assertEqual(InsuranceClaim.objects.count(), 1500)
        self.assertEqual(ClaimPrediction.objects.count(), 1500)
        self.assertEqual(Billing.objects.filter(is_flagged=True).count(), 45)

    def test_every_claim_and_payment_is_linked(self):
        self.assertFalse(InsuranceClaim.objects.exclude(patient=F("bill__patient")).exists())
        self.assertFalse(Payment.objects.exclude(patient=F("bill__patient")).exists())
        self.assertFalse(Billing.objects.exclude(patient=F("appointment__patient")).exists())
        added = Billing.objects.annotate(received=Coalesce(Sum("payments__amount"), Decimal(0)))
        wrong = [b.id for b in added if abs(b.received - b.amount_paid) >= Decimal("0.005")]  # SQLite adds as floats
        self.assertEqual(wrong, [])

    def test_overview_agrees_with_the_records(self):
        body = self.client.get("/api/cycle/").json()
        self.assertEqual(sum(r["bills"] for r in body["bills"]), 1500)
        self.assertAlmostEqual(sum(r["collected"] for r in body["bills"]),
                               float(Payment.objects.aggregate(total=Sum("amount"))["total"]), places=1)
        self.assertAlmostEqual(sum(r["claimed"] for r in body["bills"]), sum(r["amount"] for r in body["claims"]), places=1)

    def test_offline_copy_matches_the_database(self):
        folder = Path(settings.BASE_DIR) / "docs" / "demo"
        saved, bills = (json.loads((folder / f"{n}.json").read_text(encoding="utf-8")) for n in ("revenue", "bills"))
        body = self.client.get("/api/cycle/").json()
        for name in ("visits", "bills", "claims", "denied", "unusual"):
            self.assertEqual(saved[name], body[name], name)
        for bill in (1, 830, 1500):
            live = self.client.get(f"/api/cycle/bills/{bill}/").json()
            live.pop("source")
            self.assertEqual(bills[bill - 1], live)

    def test_a_bill_story_adds_up_and_names_nobody(self):
        body = self.client.get("/api/cycle/bills/830/").json()
        self.assertAlmostEqual(body["bill"]["billed"] - sum(p["amount"] for p in body["payments"]), body["owed"], places=2)
        self.assertEqual(set(body["patient"]), {"age", "gender"})
        self.assertEqual(self.client.get("/api/cycle/bills/999999/").status_code, 404)

    def test_old_unlinked_data_is_replaced_once(self):
        Payment.objects.filter(id__gt=1500).delete()
        Payment.objects.update(bill=None)
        call_command("seed_data", "--if-outdated", stdout=StringIO())
        self.assertFalse(Payment.objects.filter(bill=None).exists())
        out = StringIO()
        call_command("seed_data", "--if-outdated", stdout=out)
        self.assertIn("nothing to seed", out.getvalue())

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

    def sign_in(self):
        self.client.force_authenticate(get_user_model().objects.create_superuser("tester"))
        self.patient = make_patient()
        self.visit = Appointment.objects.create(patient=self.patient, appointment_date=timezone.now(), doctor_name="Dr. A",
                                                reason="Checkup", status="Completed")

    def post(self, path, status=201, **body):
        response = self.client.post(f"/api/{path}/", body, format="json")
        self.assertEqual(response.status_code, status, response.content)
        return response.json()

    def bill(self, **changes):
        return self.post("billing", **{"patient": self.patient.id, "appointment": self.visit.id,
                                       "bill_date": "2026-01-02", "total_amount": "100.00", **changes})

    def test_visit_to_payment(self):
        self.sign_in()
        bill = self.bill(amount_paid="90.00")  # typed-in totals are ignored
        self.assertEqual(bill["amount_paid"], "0.00")
        self.post("claims", patient=self.patient.id, bill=bill["id"], provider="Insurer A", policy_number="P1",
                  claim_amount="80.00", claim_date="2026-01-05", approved=True)
        self.post("payments", bill=bill["id"], payer="Insurer", amount="80.00", payment_date="2026-02-01")
        self.post("payments", 400, bill=bill["id"], payer="Patient", amount="20.01", payment_date="2026-02-02")
        paid = self.post("payments", bill=bill["id"], payer="Patient", amount="20.00", payment_date="2026-02-02")
        self.assertEqual(paid["patient"], self.patient.id)
        story = self.client.get(f"/api/cycle/bills/{bill['id']}/").json()
        self.assertEqual((story["owed"], len(story["claims"]), len(story["payments"])), (0, 1, 2))
        self.assertEqual(self.client.patch(f"/api/payments/{paid['id']}/", {"amount": "1"}).status_code, 405)

    def test_links_must_stay_with_one_patient(self):
        self.sign_in()
        other = Patient.objects.create(name="Other", age=50, gender="Male", address="x", phone_number="+91", email="o@example.com")
        self.post("billing", 400, patient=other.id, appointment=self.visit.id, bill_date="2026-01-02", total_amount="10")
        bill = self.bill()
        claim = {"bill": bill["id"], "provider": "Insurer A", "policy_number": "P1", "claim_date": "2026-01-05"}
        self.post("claims", 400, patient=other.id, claim_amount="80.00", **claim)
        self.post("claims", 400, patient=self.patient.id, claim_amount="100.01", **claim)
        self.post("payments", 400, amount="10.00", payment_date="2026-01-05")

    def test_database_itself_refuses_an_overpaid_bill(self):
        self.sign_in()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Billing.objects.filter(id=self.bill()["id"]).update(amount_paid=101)

    def test_deleting_a_patient_removes_the_whole_chain(self):
        self.sign_in()
        bill = self.bill()
        self.post("payments", bill=bill["id"], amount="10.00", payment_date="2026-01-05")
        self.assertEqual(self.client.delete(f"/api/billing/{bill['id']}/").status_code, 409)
        self.assertEqual(self.client.delete(f"/api/patients/{self.patient.id}/").status_code, 204)
        self.assertEqual(Payment.objects.count(), 0)
