"""Deterministic synthetic data. Standard library only, so it runs without Django.

Every person, insurer, phone number and email here is invented. The approval outcome is
drawn from the rule in `approval_probability`, so model scores measure how well a model
recovers that rule, not how it would do on real claims.
"""
import math
import random
from datetime import date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
END_DATE = date(2026, 12, 15)
DAYS = 365

FIRST = {
    "Male": "Aarav Vivaan Aditya Arjun Rohan Karthik Rahul Suresh Vikram Manoj Nikhil Imran Joseph Harish".split(),
    "Female": "Ananya Diya Priya Kavya Sneha Meera Lakshmi Fatima Pooja Nisha Divya Asha Ritu Mary".split(),
}
LAST = "Reddy Sharma Nair Iyer Patel Khan Gupta Das Menon Rao Singh Joshi Thomas Verma Pillai Bose".split()
CITIES = [("Hyderabad", "500"), ("Kozhikode", "673"), ("Bengaluru", "560"), ("Chennai", "600"),
          ("Mumbai", "400"), ("Pune", "411"), ("Delhi", "110"), ("Kolkata", "700")]
SPECIALTIES = ["Cardiology", "Orthopaedics", "General Medicine", "Paediatrics", "Neurology", "Oncology"]
# Fictional insurers; the number shifts approval odds in the synthetic rule.
INSURERS = {"Insurer A": 0.5, "Insurer B": 0.2, "Insurer C": 0.0, "Insurer D": -0.3, "Insurer E": -0.7}
HOSPITAL_TYPES = {"Government": 0.4, "Private": -0.2, "Trust": 0.1}
CONDITIONS = [("Hypertension", "Lifestyle advice and medication"), ("Type 2 diabetes", "Medication review"),
              ("Fracture", "Immobilisation"), ("Asthma", "Inhaler therapy"), ("Migraine", "Symptom management")]
MEDICATIONS = [("Amlodipine", "5 mg"), ("Metformin", "500 mg"), ("Paracetamol", "500 mg"),
               ("Salbutamol", "100 mcg"), ("Atorvastatin", "10 mg")]
TESTS = ["Complete blood count", "Lipid profile", "HbA1c", "Chest X-ray", "ECG"]
PURPOSES = ["Checkup", "Surgery", "Consultation", "Follow-up"]

MODEL_ORDER = ["MedicalProvider", "Patient", "Appointment", "MedicalHistory", "Billing",
               "InsuranceClaim", "Medication", "Payment", "MedicalTest"]


def table_name(model):
    return f"medical_records_{model.lower()}"


def approval_probability(amount, age, pre_auth, hospital_type, insurer):
    score = (0.35 + 1.7 * pre_auth - 0.9 * math.log(amount / 40000)
             - 0.008 * (age - 45) + HOSPITAL_TYPES[hospital_type] + INSURERS[insurer])
    return 1 / (1 + math.exp(-score))


def link_revenue_cycle(data, rng):
    """Give every claim the visit and bill it came from, then the payments that followed.

    The insurer is claimed for most of the bill and the patient owes the rest. An approved claim
    is paid by the insurer; a denied one leaves the patient with the whole bill, which is paid
    far less often. Returns the ids of bills made ten times too large, like a slipped decimal point.
    """
    doctors, inflated, visits = [d["name"] for d in data["MedicalProvider"]], set(), []
    for claim in data["InsuranceClaim"]:
        i, pid, claimed = claim["id"], claim["patient_id"], claim["claim_amount"]
        visited = claim["claim_date"] - timedelta(days=rng.randint(4, 14))
        purpose = rng.choices(PURPOSES, [5, 70, 15, 10] if claimed > 90000 else [45, 5, 30, 20])[0]
        visits.append({
            "id": i, "patient_id": pid,
            "appointment_date": datetime.combine(visited, time(rng.randint(9, 17), rng.choice([0, 30])), IST),
            "doctor_name": rng.choice(doctors), "reason": f"{purpose} visit", "purpose": purpose, "status": "Completed"})
        total = round(claimed * rng.uniform(1.05, 1.3), 2)
        if rng.random() < 0.02:
            total = round(total * 10, 2)
            inflated.add(i)

        payments = []
        if claim["approved"]:
            payments.append(("Insurer", claimed, claim["claim_date"] + timedelta(days=rng.randint(10, 45))))
        owed = round(total - claimed, 2) if claim["approved"] else total
        pays_all, pays_part = (0, 0.3) if i in inflated else (0.7, 0.2) if claim["approved"] else (0.15, 0.35)
        roll, when = rng.random(), claim["claim_date"] + timedelta(days=rng.randint(12, 75))
        if roll < pays_all:
            payments.append(("Patient", owed, when))
        elif roll < pays_all + pays_part:
            payments.append(("Patient", round(owed * rng.uniform(0.1, 0.6), 2), when))
        paid = 0.0
        for payer, amount, day in payments:
            if day <= END_DATE:  # later payments have not arrived yet
                paid = round(paid + amount, 2)
                data["Payment"].append({"id": len(data["Payment"]) + 1, "patient_id": pid, "bill_id": i,
                                        "payer": payer, "amount": amount, "payment_date": day})
        data["Billing"].append({
            "id": i, "patient_id": pid, "appointment_id": i, "bill_date": visited + timedelta(days=rng.randint(1, 3)),
            "total_amount": total, "amount_paid": paid, "anomaly_score": None, "is_flagged": False})
        claim["bill_id"] = i
    others = [a for a in data["Appointment"] if a["status"] != "Completed"]  # no visit, so no bill
    data["Appointment"] = visits + [{**a, "id": len(visits) + n} for n, a in enumerate(others, 1)]
    return inflated


def generate(patients=1200, claims=1500, seed=42):
    """Return ({model: [row, ...]}, set of bill ids that were inflated on purpose)."""
    rng = random.Random(seed)
    data = {name: [] for name in MODEL_ORDER}

    def day():
        return END_DATE - timedelta(days=rng.randrange(DAYS))

    def patient_id():
        return rng.randint(1, patients)

    for i in range(1, 61):
        gender = rng.choice(["Male", "Female"])
        data["MedicalProvider"].append({
            "id": i, "name": f"Dr. {rng.choice(FIRST[gender])} {rng.choice(LAST)}",
            "specialization": rng.choice(SPECIALTIES)})

    for i in range(1, patients + 1):
        gender = rng.choice(["Male", "Female"])
        first, last = rng.choice(FIRST[gender]), rng.choice(LAST)
        city, pin = rng.choice(CITIES)
        data["Patient"].append({
            "id": i, "name": f"{first} {last}", "age": min(95, max(1, round(rng.gauss(45, 19)))),
            "gender": gender, "address": f"{rng.randint(1, 200)} Sample Street, {city}",
            "pin_code": f"{pin}{rng.randint(1, 99):03d}",
            "phone_number": f"+9100000{i:05d}",  # deliberately not a dialable number
            "email": f"{first}.{last}.{i}@example.com".lower()})
    ages = {p["id"]: p["age"] for p in data["Patient"]}

    for i in range(1, 1501):
        when = day() + timedelta(days=30)
        if when > END_DATE:
            status = "Cancelled" if rng.random() < 0.05 else "Scheduled"
        else:
            status = "Cancelled" if rng.random() < 0.14 else "Completed"
        purpose = rng.choices(PURPOSES, [40, 10, 30, 20])[0]
        data["Appointment"].append({
            "id": i, "patient_id": patient_id(),
            "appointment_date": datetime.combine(when, time(rng.randint(9, 17), rng.choice([0, 30])), IST),
            "doctor_name": rng.choice(data["MedicalProvider"])["name"],
            "reason": f"{purpose} visit", "purpose": purpose, "status": status})

    for i in range(1, 1201):
        diagnosis, treatment = rng.choice(CONDITIONS)
        data["MedicalHistory"].append({
            "id": i, "patient_id": patient_id(), "provider_id": rng.randint(1, 60),
            "diagnosis": diagnosis, "treatment": treatment, "date": day()})

    for i in range(1, claims + 1):
        pid = patient_id()
        amount = round(min(900000, max(1500, rng.lognormvariate(10.6, 0.8))), 2)
        pre_auth = rng.random() < 0.55
        hospital = rng.choices(list(HOSPITAL_TYPES), [30, 50, 20])[0]
        insurer = rng.choice(list(INSURERS))
        p = approval_probability(amount, ages[pid], pre_auth, hospital, insurer)
        data["InsuranceClaim"].append({
            "id": i, "patient_id": pid, "provider": insurer, "policy_number": f"POL{i:07d}",
            "claim_amount": amount, "claim_date": day(), "has_pre_auth": pre_auth,
            "hospital_type": hospital, "approved": rng.random() < p})

    inflated = link_revenue_cycle(data, random.Random(seed + 1))

    for i in range(1, 1201):
        name, dosage = rng.choice(MEDICATIONS)
        data["Medication"].append({"id": i, "patient_id": patient_id(), "medication_name": name, "dosage": dosage})
        data["MedicalTest"].append({
            "id": i, "patient_id": patient_id(), "test_name": rng.choice(TESTS), "test_date": day(),
            "result": rng.choices(["Normal", "Abnormal"], [75, 25])[0]})
    return data, inflated
