"""Who may do what. "r" is read, "w" is create and update. Only superusers can delete.

A role is a Django group with the same name, so staff are assigned in the admin site.
"""
ROLES = {
    "Billing": {
        "patients": "r", "appointments": "r", "providers": "r", "claims": "rw", "claim-predictions": "r",
        "billing": "rw", "payments": "rw", "analytics": "r",
    },
    "Clinician": {
        "patients": "rw", "appointments": "rw", "providers": "r", "medical-history": "rw",
        "medications": "rw", "tests": "rw", "ai": "r",
    },
    "Analyst": {"analytics": "r"},  # reports only, never a patient record
    "Auditor": {"audit": "r"},
}


def allowed(user, resource, action):
    if user.is_superuser:
        return True
    if action == "d":
        return False
    names = user.groups.values_list("name", flat=True)
    return any(action in ROLES.get(name, {}).get(resource, "") for name in names)
