import json
from functools import lru_cache
from pathlib import Path

from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from access.roles import patient_scope

from .engine import Engine

DEMO = Path(__file__).resolve().parents[1] / "docs" / "demo"
DEMO_FILES = {"index.html": "text/html", "engine.js": "text/javascript", "model.json": "application/json",
              "patients.json": "application/json", "advanced.js": "text/javascript", "views.js": "text/javascript", "advanced.json": "application/json",
              "style.css": "text/css", "home.js": "text/javascript", "revenue.json": "application/json",
              "bills.json": "application/json", "bill.js": "text/javascript", "live.js": "text/javascript",
              "heading.woff": "font/woff", "text.woff": "font/woff"}


@lru_cache(maxsize=1)
def service():
    """Load the model and the facts already read from every note by `export_demo`."""
    return Engine.load(), json.loads((DEMO / "patients.json").read_text(encoding="utf-8"))


def required_text(request, field, limit):
    value = request.data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError({field: "Enter some text."})
    if len(value) > limit:
        raise ValidationError({field: f"Use at most {limit} characters."})
    return value


class SearchView(APIView):
    """POST {"question": "..."}. POST keeps clinical text out of URLs and access logs."""

    resource, post_only_reads = "ai", True

    @extend_schema(request=inline_serializer("SearchQuestion", {"question": serializers.CharField(max_length=300)}),
                   responses=OpenApiTypes.OBJECT)
    def post(self, request):
        engine, patients = service()
        scope = patient_scope(request.user, self.resource)
        if scope is not None:
            mine = set(scope)
            patients = [p for p in patients if p["id"] in mine]
        result = engine.search(required_text(request, "question", 300), patients)
        found = result.pop("patients")
        return Response({**result, "count": len(found), "patients": found[:25]})


class NormalizeView(APIView):
    """POST {"note": "..."} and get coded facts."""

    resource, post_only_reads = "ai", True

    @extend_schema(request=inline_serializer("NoteToCode", {"note": serializers.CharField(max_length=5000)}),
                   responses=OpenApiTypes.OBJECT)
    def post(self, request):
        engine, _ = service()
        result = engine.read_note(required_text(request, "note", 5000))
        for fact in result["facts"]:
            concept = engine.concepts[fact["concept"]]
            fact.update(label=concept.label, system=concept.system, code=concept.code)
        return Response(result)


def demo(request, name="index.html"):
    """The browser app. It holds synthetic data only, so it needs no login."""
    if name not in DEMO_FILES:
        raise Http404
    return FileResponse(open(DEMO / name, "rb"), content_type=DEMO_FILES[name])
