from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient


class ClinicalAiApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def sign_in(self):
        self.client.force_authenticate(get_user_model().objects.create_superuser("tester"))

    def test_login_is_required(self):
        self.assertEqual(self.client.post("/api/ai/search/", {"question": "asthma"}).status_code, 401)

    def test_search(self):
        self.sign_in()
        body = self.client.post("/api/ai/search/", {"question": "failing heart over 60"}, format="json").json()
        self.assertGreater(body["count"], 0)
        self.assertEqual({r["type"] for r in body["rules"]}, {"concept", "age"})

    def test_normalize_adds_codes(self):
        self.sign_in()
        body = self.client.post("/api/ai/normalize/", {"note": "Denies fever. Has HTN."}, format="json").json()
        self.assertEqual([(f["code"], f["status"]) for f in body["facts"]], [("R50.9", "absent"), ("I10", "present")])

    def test_empty_question_is_rejected(self):
        self.sign_in()
        self.assertEqual(self.client.post("/api/ai/search/", {"question": " "}, format="json").status_code, 400)

    def test_demo_serves_only_its_files(self):
        self.assertEqual(self.client.get("/demo/").status_code, 200)
        for name in ("style.css", "home.js", "revenue.json", "bills.json", "bill.js", "heading.woff", "text.woff"):
            self.assertEqual(self.client.get(f"/demo/{name}").status_code, 200, name)
        self.assertEqual(self.client.get("/demo/settings.py").status_code, 404)
