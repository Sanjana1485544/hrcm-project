"""Draw and damage synthetic lab reports, then train and test the reader.

    python -m clinical_ai.scans
"""
import json
import random
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .engine import DATA, Engine
from .vision import CHARS, Cnn, cells, doubtful, edit_distance, read_page

# Font families. The test families are never used for training.
TRAIN_FONTS = ["DejaVu Sans Mono", "DejaVu Sans Mono:bold", "Liberation Mono", "Liberation Mono:bold", "Courier 10 Pitch",
               "LM Mono 10", "Courier:bold"]
TEST_FONTS = ["FreeMono:bold", "LM Mono Light 10:bold", "Noto Sans Mono CJK JP"]
PEOPLE = ["Asha Rao", "Vikram Nair", "Meera Joshi", "Rahul Das", "Fatima Khan", "Joseph Thomas"]
TESTS = {"a1c": ("HbA1c", "%", 5, 11), "glucose": ("Blood glucose", "mg/dL", 70, 260), "creat": ("Creatinine", "mg/dL", 0.6, 4),
         "hgb": ("Hemoglobin", "g/dL", 8, 16), "ldl": ("LDL cholesterol", "mg/dL", 70, 190),
         "potassium": ("Potassium", "mmol/L", 3.2, 5.8), "tsh": ("TSH", "mIU/L", 0.5, 12)}


def font(name, size):
    """Font files can bundle several faces, so the index matters as well as the path."""
    found = subprocess.run(["fc-match", "-f", "%{file}|%{index}", name], capture_output=True, text=True, check=True).stdout
    path, index = found.split("|")
    return ImageFont.truetype(path, size, index=int(index))


def report(rng):
    """Text of one report, with its answer key."""
    private = {"name": rng.choice(PEOPLE), "uhid": str(rng.randint(100000, 999999)), "phone": f"+91 00000 {rng.randint(10000, 99999)}",
               "doctor": "Dr. " + rng.choice(PEOPLE).split()[1], "dob": f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/{rng.randint(1940, 2005)}"}
    chosen = rng.sample(list(TESTS), 5)
    labs = {k: round(rng.uniform(*TESTS[k][2:]), 1) for k in chosen}
    lines = ["CITY HOSPITAL - LABORATORY REPORT", "", f"Patient: {private['name']}", f"UHID: {private['uhid']}", f"DOB: {private['dob']}",
             f"Phone: {private['phone']}", f"Doctor: {private['doctor']}", "", "Test                Result"]
    lines += [f"{TESTS[k][0]:<20}{v} {TESTS[k][1]}" for k, v in labs.items()]
    lines += ["", "Notes: Known type 2 diabetes and", "hypertension. Denies chest pain.", "Taking metformin, amlodipine."]
    return lines, private, labs


def practice_page(rng):
    return ["".join(rng.choice(CHARS[:-1]) if rng.random() < 0.86 else " " for _ in range(36)).rstrip() for _ in range(16)]


def draw(lines, face, size=22, step=30, left=50, top=44):
    f = font(face, size) if isinstance(face, str) else face
    width = max(f.getlength("M"), 1)
    page = Image.new("L", (int(2 * left + width * 40), 2 * top + step * len(lines)), 245)
    pen = ImageDraw.Draw(page)
    for r, line in enumerate(lines):
        pen.text((left, top + r * step), line, font=f, fill=30)
    return page


def damage(page, rng, tilt=0.0, blur=0.0, noise=0.0, shadow=0.0, stain=False):
    page = page.rotate(tilt, Image.BICUBIC, fillcolor=245)
    if blur:
        page = page.filter(ImageFilter.GaussianBlur(blur))
    g = np.asarray(page).astype(float)
    h, w = g.shape
    if shadow:
        g = g * (1 - shadow * np.linspace(0, 1, w)[None])
    if stain:
        y, x = np.mgrid[0:h, 0:w]
        ring = np.hypot(y - rng.uniform(0.3, 0.7) * h, x - rng.uniform(0.3, 0.7) * w) / (0.16 * w)
        g = g * (1 - 0.22 * np.exp(-((ring - 1) * 7) ** 2) - 0.07 * (ring < 1))
    if noise:
        g = g + np.random.default_rng(rng.randrange(2 ** 31)).normal(0, noise, g.shape)
    return np.clip(g, 0, 255).astype(np.uint8)


def labelled(gray, lines):
    """Cells from the real pipeline, labelled by position. None if the grid did not line up."""
    patches, places, _ = cells(gray)
    truth = [(r, c, ch) for r, line in enumerate(lines) for c, ch in enumerate(line) if ch != " "]
    r0, c0 = min(r for r, _, _ in truth), min(c for _, c, _ in truth)
    key = {(r - r0, c - c0): ch for r, c, ch in truth}
    pr, pc = min(r for r, _ in places), min(c for _, c in places)
    hits = [(patch, key.get((r - pr, c - pc))) for patch, (r, c) in zip(patches, places)]
    if sum(ch is not None for _, ch in hits) < 0.97 * len(key) or len(hits) > 1.3 * len(key):
        return None
    return [(p, CHARS.index(ch or " ")) for p, ch in hits]


def random_damage(rng):
    return {"tilt": rng.uniform(-6, 6), "blur": rng.uniform(0, 1.6), "noise": rng.uniform(0, 28), "shadow": rng.uniform(0, 0.5),
            "stain": rng.random() < 0.4}


def train(pages=420, seed=1):
    rng, x, y, lost = random.Random(seed), [], [], 0
    faces = [font(f, s) for f in TRAIN_FONTS for s in (20, 22, 24)]
    for i in range(pages):
        lines = report(rng)[0] if i % 4 == 0 else practice_page(rng)
        found = labelled(damage(draw(lines, rng.choice(faces)), rng, **random_damage(rng)), lines)
        if found is None:
            lost += 1
            continue
        x += [p for p, _ in found]
        y += [k for _, k in found]
    x, y = np.array(x, np.float32), np.array(y)
    print(f"{len(x)} character images from {pages - lost} pages; {lost} pages did not line up")
    return Cnn(seed=seed).fit(x, y)


LEVELS = {"clean": {}, "tilted": {"tilt": 5}, "blurred": {"blur": 1.4}, "noisy": {"noise": 26}, "shadow and stain": {"shadow": 0.5, "stain": True},
          "all together": {"tilt": -4, "blur": 1.0, "noise": 18, "shadow": 0.35, "stain": True}}


def test(cnn, engine, each=12, seed=50):
    """Character errors, lab values and leaked identifiers on fonts the CNN never saw."""
    out = {}
    for level, settings in LEVELS.items():
        rng = random.Random(seed)
        wrong = total = labs_right = labs_total = hidden = identifiers = flat_wrong = silent = 0
        for i in range(each):
            lines, private, labs = report(rng)
            gray = damage(draw(lines, TEST_FONTS[i % len(TEST_FONTS)]), rng, **settings)
            page = read_page(cnn, gray)
            truth = "\n".join(re_space(x) for x in lines)
            wrong += edit_distance("\n".join(re_space(x) for x in page["lines"]), truth)
            total += len(truth)
            if settings.get("tilt"):
                flat = read_page(cnn, gray, straighten=False)
                flat_wrong += min(len(truth), edit_distance("\n".join(re_space(x) for x in flat["lines"]), truth))
            facts = engine.read_note("\n".join(page["lines"]))["facts"]
            values = {f["concept"]: f.get("value") for f in facts if f["kind"] == "lab"}
            labs_right += sum(values.get(k) == v for k, v in labs.items())
            for f in facts:  # a wrong number nobody is warned about is the worst outcome
                if f["kind"] == "lab" and f.get("value") is not None and labs.get(f["concept"]) != f["value"]:
                    row, start = place(page["lines"], f["end"])
                    silent += not (doubtful(page, row, start, start + 22) or not f["plausible"])
            labs_total += len(labs)
            for label, value in (("Patient", private["name"]), ("UHID", private["uhid"]), ("DOB", private["dob"]),
                                 ("Phone", private["phone"]), ("Doctor", private["doctor"])):
                identifiers += 1
                hidden += any(b - a >= len(value) and k == {"Patient": "name", "UHID": "record number", "DOB": "date", "Phone": "phone",
                                                            "Doctor": "name"}[label] and abs(a - len(label) - 2) <= 1 for _, a, b, k in page["private"])
        out[level] = {"pages": each, "characters_right": 1 - wrong / total, "labs_right": labs_right, "labs": labs_total, "wrong_without_warning": silent,
                      "hidden": hidden, "identifiers": identifiers}
        if settings.get("tilt"):
            out[level]["characters_right_without_straightening"] = 1 - flat_wrong / total
    return out


def place(lines, offset):
    """Row and column of a position in the joined text."""
    for row, line in enumerate(lines):
        if offset <= len(line):
            return row, offset
        offset -= len(line) + 1
    return len(lines) - 1, 0


def re_space(line):
    return " ".join(line.split())


def main():
    cnn = train()
    np.savez_compressed(DATA / "cnn.npz", **{k: v.astype(np.float16) for k, v in cnn.w.items()})
    results = test(load(), Engine.load())
    (DATA / "scan_metrics.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=1))


def load():
    saved = np.load(DATA / "cnn.npz")
    return Cnn({k: saved[k].astype(np.float32) for k in saved.files})


if __name__ == "__main__":
    main()
