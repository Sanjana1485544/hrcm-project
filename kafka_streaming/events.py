"""Event payloads. Names, phone numbers, emails and addresses are never published."""
import uuid

from django.utils import timezone

from medical_records.models import Appointment, Billing, InsuranceClaim, Patient

from .models import OutboxEvent


def _patient(p):
    return {"patient_id": p.id, "age": p.age, "gender": p.gender}


def _appointment(a):
    return {"appointment_id": a.id, "patient_id": a.patient_id, "purpose": a.purpose, "status": a.status}


def _billing(b):
    return {"billing_id": b.id, "patient_id": b.patient_id, "appointment_id": b.appointment_id,
            "total_amount": float(b.total_amount), "amount_paid": float(b.amount_paid)}


def _claim(c):
    return {"claim_id": c.id, "patient_id": c.patient_id, "bill_id": c.bill_id, "claim_amount": float(c.claim_amount),
            "patient_age": c.patient.age, "has_pre_auth": int(c.has_pre_auth),
            "hospital_type": c.hospital_type, "provider": c.provider}


EVENTS = {
    Patient: ("patient", _patient),
    Appointment: ("appointment", _appointment),
    Billing: ("billing", _billing),
    InsuranceClaim: ("insurance_claim", _claim),
}


def build_event(instance, action):
    entity, serialize = EVENTS[type(instance)]
    event_id = uuid.uuid4()
    payload = {"event_id": str(event_id), "event_type": f"{entity}.{action}",
               "event_time": timezone.now().isoformat(), "data": serialize(instance)}
    return OutboxEvent(event_id=event_id, event_type=payload["event_type"], key=str(payload["data"]["patient_id"]),
                       payload=payload)
