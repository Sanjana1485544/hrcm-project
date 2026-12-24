"""Who may do what. "r" is read, "w" is create and update. Only superusers can delete.

A role is a Django group with the same name, so staff are assigned in the admin site.
"""
ROLES = {
    "Billing": {
        "patients": "r", "appointments": "r", "providers": "r", "claims": "rw", "claim-predictions": "r",
        "billing": "rw", "payments": "rw", "analytics": "r", "cycle": "r",
    },
    "Clinician": {
        "patients": "rw", "appointments": "rw", "providers": "r", "medical-history": "rw",
        "medications": "rw", "tests": "rw", "ai": "r", "emergency-access": "w",
    },
    "Analyst": {"analytics": "r"},  # reports only, never a patient record
    "Auditor": {"audit": "r"},
    "Demo": {"cycle": "r"},  # visitors to the public site: totals and unnamed bills, nothing to change
}


# These roles reach only the patients assigned to them. Billing staff work across all patients.
ASSIGNED_PATIENTS_ONLY = {"Clinician"}


def allowed(user, resource, action):
    if user.is_superuser:
        return True
    if action == "d":
        return False
    names = user.groups.values_list("name", flat=True)
    return any(action in ROLES.get(name, {}).get(resource, "") for name in names)


def patient_scope(user, resource):
    """None means every patient. Otherwise, the ids of the patients this user may reach."""
    if user.is_superuser:
        return None
    names = set(user.groups.values_list("name", flat=True))
    granting = {name for name in names if resource in ROLES.get(name, {})}
    if granting - ASSIGNED_PATIENTS_ONLY:
        return None
    from .models import CareAssignment

    return CareAssignment.objects.active().filter(user=user).values_list("patient_id", flat=True)
