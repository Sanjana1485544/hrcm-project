import unittest
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.db import DatabaseError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from medical_records.models import Billing, Medication, Patient, Payment
from medical_records.views import VIEWSETS

from .models import AuditEvent, CareAssignment
from .roles import ROLES


def client_for(role=None, **extra):
    user = get_user_model().objects.create_user(f"{role or 'nobody'}-user", password="Hx7-test-only-pass", **extra)
    if role:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
    client = APIClient()
    client.force_authenticate(user)
    return client


def make_bill(patient=None, total=1000):
    return Billing.objects.create(patient=patient or make_patient(), bill_date="2026-01-01", total_amount=total)


def make_patient(n=1):
    return Patient.objects.create(name=f"Test Person {n}", age=40, gender="Female", address="1 Sample Street",
                                  phone_number=f"+91000000000{n}", email=f"test{n}@example.com")


class RoleTests(TestCase):
    def test_every_role_sees_exactly_its_resources(self):
        for role, rules in ROLES.items():
            client = client_for(role)
            for resource in VIEWSETS:
                with self.subTest(role=role, resource=resource):
                    expected = 200 if "r" in rules.get(resource, "") else 403
                    self.assertEqual(client.get(f"/api/{resource}/").status_code, expected)
            self.assertEqual(client.get("/api/analytics/").status_code, 200 if "analytics" in rules else 403)
            search = client.post("/api/ai/search/", {"question": "asthma"}, format="json")
            self.assertEqual(search.status_code, 200 if "ai" in rules else 403)

    def test_user_without_a_role_sees_nothing(self):
        client = client_for()
        self.assertEqual({client.get(f"/api/{r}/").status_code for r in VIEWSETS}, {403})

    def test_read_does_not_give_write(self):
        body = {"name": "A", "age": 30, "gender": "Male", "address": "x", "email": "a@example.com"}
        self.assertEqual(client_for("Billing").post("/api/patients/", body).status_code, 403)
        self.assertEqual(client_for("Clinician").post("/api/patients/", body).status_code, 201)

    def test_only_superusers_delete(self):
        bill = make_bill()
        self.assertEqual(client_for("Billing").delete(f"/api/billing/{bill.id}/").status_code, 403)
        self.assertEqual(client_for(is_superuser=True).delete(f"/api/billing/{bill.id}/").status_code, 204)

    def test_a_view_that_names_no_resource_is_refused(self):
        with patch.object(VIEWSETS["patients"], "resource", None):
            self.assertEqual(client_for("Clinician").get("/api/patients/").status_code, 403)


class AssignedPatientTests(TestCase):
    def setUp(self):
        self.client = client_for("Clinician")
        self.user = get_user_model().objects.get(username="Clinician-user")
        self.mine, self.other = make_patient(1), make_patient(2)
        CareAssignment.objects.create(user=self.user, patient=self.mine)
        for patient in (self.mine, self.other):
            Medication.objects.create(patient=patient, medication_name="Aspirin", dosage="75 mg")

    def names(self, url):
        return [row.get("name") or row["patient"] for row in self.client.get(url).json()["results"]]

    def test_clinician_sees_only_assigned_patients(self):
        self.assertEqual(self.names("/api/patients/"), ["Test Person 1"])
        self.assertEqual(self.names("/api/medications/"), [self.mine.id])
        self.assertEqual(self.client.get(f"/api/patients/{self.other.id}/").status_code, 404)

    def test_billing_staff_see_all_patients(self):
        self.assertEqual(client_for("Billing").get("/api/patients/").json()["count"], 2)

    def test_a_second_role_does_not_widen_clinical_records(self):
        self.user.groups.add(Group.objects.get_or_create(name="Billing")[0])
        self.assertEqual(self.names("/api/medications/"), [self.mine.id])

    def test_cannot_write_to_or_move_records_to_another_patient(self):
        body = {"patient": self.other.id, "medication_name": "Aspirin", "dosage": "75 mg"}
        self.assertEqual(self.client.post("/api/medications/", body).status_code, 403)
        own = Medication.objects.get(patient=self.mine)
        self.assertEqual(self.client.patch(f"/api/medications/{own.id}/", {"patient": self.other.id}).status_code, 403)

    def test_registering_a_patient_assigns_them(self):
        body = {"name": "New", "age": 30, "gender": "Male", "address": "x", "email": "new@example.com"}
        self.client.post("/api/patients/", body)
        self.assertEqual(self.names("/api/patients/"), ["Test Person 1", "New"])

    def test_emergency_access_needs_a_reason_and_expires(self):
        url = f"/api/patients/{self.other.id}/emergency-access/"
        self.assertEqual(self.client.post(url, {"reason": "why not"}).status_code, 400)
        self.assertEqual(self.client.post(url, {"reason": "Collapsed in the waiting room"}).status_code, 201)
        self.assertEqual(self.client.get(f"/api/patients/{self.other.id}/").status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(path=url, status=201).exists())
        CareAssignment.objects.filter(patient=self.other).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get(f"/api/patients/{self.other.id}/").status_code, 404)

    def test_only_clinicians_can_use_emergency_access(self):
        url = f"/api/patients/{self.other.id}/emergency-access/"
        self.assertEqual(client_for("Analyst").post(url, {"reason": "Just being curious"}).status_code, 403)

    def test_note_search_covers_only_assigned_patients(self):
        fake = [{"id": i, "age": 40, "gender": "Female", "note": "", "present": ["asthma"], "labs": {}} for i in (self.mine.id, self.other.id)]
        from clinical_ai import views
        with patch.object(views, "service", return_value=(views.service()[0], fake)):
            found = self.client.post("/api/ai/search/", {"question": "asthma"}, format="json").json()
        self.assertEqual([p["id"] for p in found["patients"]], [self.mine.id])


class AuditTests(TestCase):
    def test_allowed_and_refused_requests_are_recorded(self):
        client = client_for("Analyst")
        client.get("/api/analytics/denial_rate/")
        client.get("/api/patients/?search=Asha")
        events = list(AuditEvent.objects.order_by("id").values_list("username", "path", "status"))
        self.assertEqual(events, [("Analyst-user", "/api/analytics/denial_rate/", 200), ("Analyst-user", "/api/patients/", 403)])

    def test_request_id_links_response_and_audit(self):
        response = client_for("Analyst").get("/api/analytics/", headers={"X-Request-ID": "trace-12345678"})
        self.assertEqual(response["X-Request-ID"], "trace-12345678")
        self.assertTrue(AuditEvent.objects.filter(request_id="trace-12345678").exists())

    def test_unsafe_request_id_is_replaced(self):
        response = APIClient().get("/demo/", headers={"X-Request-ID": "bad id\twith spaces"})
        self.assertRegex(response["X-Request-ID"], r"^[0-9a-f]{32}$")

    @unittest.skipUnless(connection.vendor == "postgresql", "The lock is a PostgreSQL trigger")
    def test_database_refuses_to_change_history(self):
        client_for("Analyst").get("/api/analytics/")
        for change in (lambda: AuditEvent.objects.update(status=200), lambda: AuditEvent.objects.all().delete()):
            with self.assertRaises(DatabaseError), transaction.atomic():
                change()
        self.assertEqual(AuditEvent.objects.count(), 1)


class RetryTests(TestCase):
    def setUp(self):
        self.client = client_for("Billing")
        self.body = {"bill": make_bill().id, "payment_date": "2026-01-01", "amount": "500.00"}

    def pay(self, key, **changes):
        return self.client.post("/api/payments/", {**self.body, **changes}, format="json", headers={"Idempotency-Key": key})

    def test_retry_returns_the_first_answer(self):
        first, second = self.pay("abc"), self.pay("abc")
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        self.assertEqual(first.json(), second.json())
        self.assertEqual(second["Idempotent-Replay"], "true")
        self.assertEqual(Payment.objects.count(), 1)

    def test_same_key_with_a_different_amount_is_refused(self):
        self.pay("abc")
        self.assertEqual(self.pay("abc", amount="900.00").status_code, 422)
        self.assertEqual(Payment.objects.count(), 1)

    def test_failed_request_does_not_use_up_the_key(self):
        self.assertEqual(self.pay("abc", amount="lots").status_code, 400)
        self.assertEqual(self.pay("abc").status_code, 201)

    def test_different_keys_are_different_payments(self):
        self.pay("a"), self.pay("b")
        self.assertEqual(Payment.objects.count(), 2)


@unittest.skipUnless(connection.vendor == "postgresql", "SQLite allows one writer at a time")
class SimultaneousRetryTests(TransactionTestCase):
    def pay_twenty_times(self, amount, key):
        user = get_user_model().objects.create_superuser("root", password="Hx7-test-only-pass")
        bill = make_bill()
        body = {"bill": bill.id, "payment_date": "2026-01-01", "amount": amount}

        def pay(n):
            client = APIClient()
            client.force_authenticate(user)
            try:
                return client.post("/api/payments/", body, format="json", headers={"Idempotency-Key": key(n)}).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(20) as pool:
            codes = list(pool.map(pay, range(20)))
        bill.refresh_from_db()
        return codes, bill.amount_paid

    def test_twenty_copies_make_one_payment(self):
        codes, paid = self.pay_twenty_times("500.00", lambda n: "same")
        self.assertEqual(set(codes), {201})
        self.assertEqual((Payment.objects.count(), paid), (1, 500))

    def test_twenty_different_payments_never_overpay_a_bill(self):
        codes, paid = self.pay_twenty_times("200.00", lambda n: f"key-{n}")
        self.assertEqual((codes.count(201), codes.count(400)), (5, 15))
        self.assertEqual((Payment.objects.count(), paid), (5, 1000))


@override_settings(DEMO_ACCESS=True)
class DemoAccessTests(TestCase):
    def setUp(self):
        cache.clear()

    def visitor(self):
        token = self.client.post("/api/demo-token/").json()["access"]
        return {"Authorization": f"Bearer {token}"}

    def test_off_unless_turned_on(self):
        with self.settings(DEMO_ACCESS=False):
            self.assertEqual(self.client.post("/api/demo-token/").status_code, 404)

    def test_visitor_reads_the_cycle_and_nothing_else(self):
        headers = self.visitor()
        self.assertEqual(self.client.get("/api/cycle/", headers=headers).status_code, 200)
        for resource in VIEWSETS:
            self.assertEqual(self.client.get(f"/api/{resource}/", headers=headers).status_code, 403, resource)
        self.assertEqual(self.client.get("/api/analytics/", headers=headers).status_code, 403)
        self.assertEqual(self.client.post("/api/cycle/", headers=headers).status_code, 403)

    def test_the_visitor_account_cannot_log_in(self):
        self.visitor()
        user = get_user_model().objects.get(username="demo-visitor")
        self.assertFalse(user.has_usable_password())

    def test_no_token_if_the_account_was_given_more_power(self):
        self.visitor()
        get_user_model().objects.filter(username="demo-visitor").update(is_superuser=True)
        self.assertEqual(self.client.post("/api/demo-token/").status_code, 404)


class ServiceTests(TransactionTestCase):
    def test_health_and_docs_need_no_login(self):
        for url in ("/healthz", "/readyz", "/api/schema/", "/api/docs/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_health_check_works_with_any_host_name(self):
        self.assertEqual(self.client.get("/readyz", headers={"Host": "10.0.0.7"}).status_code, 200)

    def test_a_forged_address_does_not_reset_the_login_limit(self):
        cache.clear()
        codes = [self.client.post("/api/token/", {"username": "x", "password": "y"},
                                  headers={"X-Forwarded-For": f"9.9.9.{n}"}).status_code for n in range(11)]
        self.assertEqual(codes[-1], 429)
        cache.clear()

    def test_password_guessing_is_slowed(self):
        cache.clear()
        codes = [self.client.post("/api/token/", {"username": "x", "password": "y"}).status_code for _ in range(11)]
        self.assertEqual(codes, [401] * 10 + [429])
        cache.clear()

    def test_token_login_carries_the_role(self):
        cache.clear()
        client_for("Analyst")
        token = self.client.post("/api/token/", {"username": "Analyst-user", "password": "Hx7-test-only-pass"}).json()["access"]
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.client.get("/api/analytics/", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/patients/", headers=headers).status_code, 403)
