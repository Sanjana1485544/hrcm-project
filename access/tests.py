import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.db import DatabaseError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from medical_records.models import Billing, Patient, Payment
from medical_records.views import VIEWSETS

from .models import AuditEvent
from .roles import ROLES


def client_for(role=None, **extra):
    user = get_user_model().objects.create_user(f"{role or 'nobody'}-user", password="Hx7-test-only-pass", **extra)
    if role:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
    client = APIClient()
    client.force_authenticate(user)
    return client


def make_patient():
    return Patient.objects.create(name="Test Person", age=40, gender="Female", address="1 Sample Street",
                                  phone_number="+910000000001", email="test@example.com")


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
        bill = Billing.objects.create(patient=make_patient(), bill_date="2026-01-01", total_amount=10, amount_paid=5)
        self.assertEqual(client_for("Billing").delete(f"/api/billing/{bill.id}/").status_code, 403)
        self.assertEqual(client_for(is_superuser=True).delete(f"/api/billing/{bill.id}/").status_code, 204)

    def test_a_view_that_names_no_resource_is_refused(self):
        with patch.object(VIEWSETS["patients"], "resource", None):
            self.assertEqual(client_for("Clinician").get("/api/patients/").status_code, 403)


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
        response = APIClient().get("/healthz", headers={"X-Request-ID": "bad id\twith spaces"})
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
        self.body = {"patient": make_patient().id, "payment_date": "2026-01-01", "amount": "500.00"}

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
    def test_twenty_at_once_make_one_payment(self):
        user = get_user_model().objects.create_superuser("root", password="Hx7-test-only-pass")
        body = {"patient": make_patient().id, "payment_date": "2026-01-01", "amount": "500.00"}

        def pay(_):
            client = APIClient()
            client.force_authenticate(user)
            try:
                return client.post("/api/payments/", body, format="json", headers={"Idempotency-Key": "same"}).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(20) as pool:
            codes = list(pool.map(pay, range(20)))
        self.assertEqual(set(codes), {201})
        self.assertEqual(Payment.objects.count(), 1)


class ServiceTests(TestCase):
    def test_health_and_docs_need_no_login(self):
        for url in ("/healthz", "/readyz", "/api/schema/", "/api/docs/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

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
