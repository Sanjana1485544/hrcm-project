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

MODEL_ORDER = ["MedicalProvider", "Patient", "Appointment", "MedicalHistory", "InsuranceClaim",
               "Billing", "Medication", "Payment", "MedicalTest"]


def table_name(model):
    return f"medical_records_{model.lower()}"


def approval_probability(amount, age, pre_auth, hospital_type, insurer):
    score = (0.35 + 1.7 * pre_auth - 0.9 * math.log(amount / 40000)
             - 0.008 * (age - 45) + HOSPITAL_TYPES[hospital_type] + INSURERS[insurer])
    return 1 / (1 + math.exp(-score))


def generate(patients=1200, claims=1500, billings=1500, seed=42):
    """Return ({model: [row, ...]}, set of billing ids that were inflated on purpose)."""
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

    inflated = set()
    for i in range(1, billings + 1):
        pid, when = patient_id(), day()
        total = min(150000, max(300, rng.lognormvariate(9.0, 0.7)))
        if rng.random() < 0.02:
            total = min(900000, total * rng.uniform(8, 20))
            inflated.add(i)
        total = round(total, 2)
        paid = total if rng.random() < 0.55 else round(total * rng.uniform(0.1, 0.95), 2)
        data["Billing"].append({
            "id": i, "patient_id": pid, "bill_date": when, "total_amount": total,
            "amount_paid": paid, "anomaly_score": None, "is_flagged": False})
        data["Payment"].append({
            "id": i, "patient_id": pid, "amount": paid,
            "payment_date": min(END_DATE, when + timedelta(days=rng.randint(0, 45)))})

    for i in range(1, 1201):
        name, dosage = rng.choice(MEDICATIONS)
        data["Medication"].append({"id": i, "patient_id": patient_id(), "medication_name": name, "dosage": dosage})
        data["MedicalTest"].append({
            "id": i, "patient_id": patient_id(), "test_name": rng.choice(TESTS), "test_date": day(),
            "result": rng.choices(["Normal", "Abnormal"], [75, 25])[0]})
    return data, inflated
