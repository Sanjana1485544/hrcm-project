"""Read a scanned, typewritten lab report. advanced.js is a port of `read_page`.

Steps: remove shadows, straighten, fit the character grid, classify each cell with a small
CNN, then find identifiers and black them out. Works on fixed-width print, as produced by
typewriters and older lab printers. Handwriting and proportional fonts are out of scope.
"""
import re

import numpy as np

CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.,:/%-+() "  # the final space is a class for specks and stains
H, W = 24, 16
SURE_CHARACTER = 0.9  # any less certain digit sends its value to a person
FORM = {"patient": "name", "name": "name", "doctor": "name", "uhid": "record number", "mrn": "record number",
        "phone": "phone", "address": "address", "dob": "date", "collected": "date"}


def ink_map(gray, window=31):
    """Darkness relative to the surrounding paper, 0 to 1, so shadows disappear."""
    g = gray.astype(np.float64)
    h, w = g.shape
    total = np.pad(g, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

    def box(r):
        y0, y1 = np.maximum(np.arange(h) - r, 0), np.minimum(np.arange(h) + r + 1, h)
        x0, x1 = np.maximum(np.arange(w) - r, 0), np.minimum(np.arange(w) + r + 1, w)
        area = (y1 - y0)[:, None] * (x1 - x0)[None]
        return (total[y1][:, x1] - total[y0][:, x1] - total[y1][:, x0] + total[y0][:, x0]) / area

    mean, g = box(window // 2), box(1)  # the 3 x 3 box removes speckle
    return np.clip((mean - g) / np.maximum(mean, 1) * 2.4 - 0.14, 0, 1)


def find_tilt(ink):
    """Angle in degrees at which rows of ink line up most sharply."""
    ys, xs = np.nonzero(ink > 0.3)
    step = max(1, len(ys) // 12000)
    ys, xs = ys[::step].astype(float), xs[::step].astype(float)

    def sharpness(angle):
        a = np.deg2rad(angle)
        rows = np.floor(ys * np.cos(a) - xs * np.sin(a) + 2000).astype(int)
        counts = np.bincount(rows, minlength=6000).astype(float)
        return float(((counts[1:] - counts[:-1]) ** 2).sum())

    best = max(np.arange(-20, 21) * 0.5, key=sharpness)
    return float(max(best + np.arange(-5, 6) * 0.1, key=sharpness))


def rotate(image, angle):
    """Rotate about the centre with bilinear sampling. Outside is empty paper (0)."""
    h, w = image.shape
    a = np.deg2rad(angle)
    y, x = np.mgrid[0:h, 0:w].astype(float)
    cy, cx = h / 2, w / 2
    sy = (y - cy) * np.cos(a) + (x - cx) * np.sin(a) + cy
    sx = -(y - cy) * np.sin(a) + (x - cx) * np.cos(a) + cx
    y0, x0 = np.floor(sy).astype(int), np.floor(sx).astype(int)
    ok = (y0 >= 0) & (x0 >= 0) & (y0 < h - 1) & (x0 < w - 1)
    y0, x0, fy, fx = np.where(ok, y0, 0), np.where(ok, x0, 0), sy - y0, sx - x0
    out = (image[y0, x0] * (1 - fy) * (1 - fx) + image[y0, x0 + 1] * (1 - fy) * fx
           + image[y0 + 1, x0] * fy * (1 - fx) + image[y0 + 1, x0 + 1] * fy * fx)
    return np.where(ok, out, 0.0)


def fit_grid(profile, low, high):
    """Find the spacing and start of evenly spaced cells: cell borders should cross little ink."""
    used = np.nonzero(profile > profile.max() * 0.03)[0]
    # Smoothing makes a border in the middle of a gap score better than one at its edge.
    reach = max(1, int(low * 0.17))
    sums = np.concatenate([[0.0], np.cumsum(np.pad(profile, reach))])
    smooth = (sums[2 * reach + 1:] - sums[:-2 * reach - 1]) / (2 * reach + 1)
    first, last = int(used[0]), int(used[-1])

    def border_ink(pitch, start):
        at = np.arange(start, last + 1, pitch)
        at = np.floor(at + 0.5).astype(int)
        at = at[(at > first) & (at < last)]
        return float(smooth[at].mean() + 0.5 * profile[at].mean()) if len(at) else 1e9

    def best_start(pitch, count):
        starts = [first - pitch + pitch * k / count for k in range(count)]
        scores = [border_ink(pitch, s) for s in starts]
        return min(scores), starts, scores

    average = profile[first:last + 1].mean()
    coarse = [(p, best_start(p, 12)[0]) for p in np.arange(int(round((high - low) / 0.1)) + 1) * 0.1 + low]
    floor = min(s for _, s in coarse)
    # Twice the true spacing also fits, so take the smallest spacing that is nearly as clean.
    pitch = next(p for p, s in coarse if s <= floor + 0.12 * average)
    fine = [(best_start(p, 24)[0], p) for p in pitch + np.arange(-10, 41) * 0.02]
    pitch = min(fine)[1]
    _, starts, scores = best_start(pitch, 24)
    start = starts[int(np.argmin(scores))]
    while start + pitch <= first:
        start += pitch
    while start > first:
        start -= pitch
    return float(pitch), float(start), int(np.ceil((last + 1 - start) / pitch))


def sample(ink, top, left, height, width):
    """Average-pool one cell into the CNN's 24 x 16 input using a summed table lookup."""
    ys = np.clip(np.floor(top + (np.arange(H) + 0.5) * height / H).astype(int), 0, ink.shape[0] - 1)
    xs = np.clip(np.floor(left + (np.arange(W) + 0.5) * width / W).astype(int), 0, ink.shape[1] - 1)
    return ink[np.ix_(ys, xs)]


def cells(gray, straighten=True):
    ink = ink_map(gray)
    tilt = find_tilt(ink) if straighten else 0.0
    if tilt:
        ink = rotate(ink, tilt)
    line, top, rows = fit_grid(ink.sum(1), 18, 40)
    pitch, left, columns = fit_grid(ink.sum(0), 9, 20)
    patches, places = [], []
    for r in range(rows):
        for c in range(columns):
            patch = sample(ink, top + r * line, left + c * pitch, line, pitch)
            if patch.sum() > 1.2:
                patches.append(patch)
                places.append((r, c))
    grid = {"tilt": tilt, "line": line, "top": top, "pitch": pitch, "left": left, "rows": rows, "columns": columns}
    return np.array(patches).reshape(-1, H, W), places, grid


class Cnn:
    """Two convolution layers, two dense layers, about 20,000 weights."""
    SHAPES = {"a": (12, 1, 5, 5), "ab": (12,), "b": (24, 12, 3, 3), "bb": (24,), "c": (192, 64), "cb": (64,),
              "d": (64, len(CHARS)), "db": (len(CHARS),)}

    def __init__(self, weights=None, seed=0):
        rng = np.random.default_rng(seed)
        self.w = weights or {k: np.zeros(s, np.float32) if len(s) == 1 else
                             (rng.normal(0, np.sqrt(2 / (s[0] if len(s) == 2 else np.prod(s[1:]))), s)).astype(np.float32)
                             for k, s in self.SHAPES.items()}

    @staticmethod
    def _windows(x, k):
        n, c, h, w = x.shape
        v = np.lib.stride_tricks.sliding_window_view(x, (k, k), axis=(2, 3))
        return v.transpose(0, 2, 3, 1, 4, 5).reshape(n * (h - k + 1) * (w - k + 1), c * k * k), (n, h - k + 1, w - k + 1)

    def _conv(self, x, w, b):
        flat, (n, h, wd) = self._windows(x, w.shape[2])
        return (flat @ w.reshape(w.shape[0], -1).T + b).reshape(n, h, wd, -1).transpose(0, 3, 1, 2), flat

    @staticmethod
    def _pool(x):
        n, c, h, w = x.shape
        blocks = x.reshape(n, c, h // 2, 2, w // 2, 2).transpose(0, 1, 2, 4, 3, 5).reshape(n, c, h // 2, w // 2, 4)
        return blocks.max(-1), blocks.argmax(-1)

    def forward(self, x):
        w, s = self.w, {}
        x = x.reshape(-1, 1, H, W).astype(np.float32)
        z1, s["f1"] = self._conv(x, w["a"], w["ab"])
        s["m1"] = z1 > 0
        p1, s["i1"] = self._pool(z1 * s["m1"])
        z2, s["f2"] = self._conv(p1, w["b"], w["bb"])
        s["m2"], s["p1"] = z2 > 0, p1.shape
        p2, s["i2"] = self._pool(z2 * s["m2"])
        s["flat"] = p2.reshape(len(x), -1)
        z3 = s["flat"] @ w["c"] + w["cb"]
        s["h"] = z3 * (z3 > 0)
        logits = s["h"] @ w["d"] + w["db"]
        p = np.exp(logits - logits.max(1, keepdims=True))
        return p / p.sum(1, keepdims=True), s

    @staticmethod
    def _unpool(g, index):
        n, c, h, w = g.shape
        out = np.zeros((n, c, h, w, 4), g.dtype)
        np.put_along_axis(out, index[..., None], g[..., None], -1)
        return out.reshape(n, c, h, w, 2, 2).transpose(0, 1, 2, 4, 3, 5).reshape(n, c, h * 2, w * 2)

    def gradients(self, x, y):
        p, s = self.forward(x)
        n, w, g = len(y), self.w, {}
        d = p.copy()
        d[np.arange(n), y] -= 1
        d /= n
        g["d"], g["db"] = s["h"].T @ d, d.sum(0)
        d = (d @ w["d"].T) * (s["h"] > 0)
        g["c"], g["cb"] = s["flat"].T @ d, d.sum(0)
        d = self._unpool((d @ w["c"].T).reshape(n, 24, 4, 2), s["i2"]) * s["m2"]
        flat = d.transpose(0, 2, 3, 1).reshape(-1, 24)
        g["b"], g["bb"] = (flat.T @ s["f2"]).reshape(w["b"].shape), flat.sum(0)
        back = (flat @ w["b"].reshape(24, -1)).reshape(n, 8, 4, 12, 3, 3)
        d = np.zeros(s["p1"], np.float32)
        for i in range(3):
            for j in range(3):
                d[:, :, i:i + 8, j:j + 4] += back[:, :, :, :, i, j].transpose(0, 3, 1, 2)
        d = self._unpool(d, s["i1"]) * s["m1"]
        flat = d.transpose(0, 2, 3, 1).reshape(-1, 12)
        g["a"], g["ab"] = (flat.T @ s["f1"]).reshape(w["a"].shape), flat.sum(0)
        return g, float(-np.log(p[np.arange(n), y] + 1e-9).mean())

    def fit(self, x, y, epochs=6, batch=128, rate=0.002, seed=0):
        rng = np.random.default_rng(seed)
        m, v, t = ({k: np.zeros_like(a) for k, a in self.w.items()} for _ in range(2)), None, 0
        m, v = m
        for epoch in range(epochs):
            order, losses = rng.permutation(len(x)), []
            step = rate * (0.35 ** (epoch / max(1, epochs - 1) * 2))
            for i in range(0, len(x) - batch + 1, batch):
                pick = order[i:i + batch]
                g, loss = self.gradients(x[pick], y[pick])
                losses.append(loss)
                t += 1
                for k in self.w:
                    m[k] = 0.9 * m[k] + 0.1 * g[k]
                    v[k] = 0.999 * v[k] + 0.001 * g[k] ** 2
                    self.w[k] -= (step * (m[k] / (1 - 0.9 ** t)) / (np.sqrt(v[k] / (1 - 0.999 ** t)) + 1e-8)).astype(np.float32)
            print(f"  epoch {epoch + 1}: loss {np.mean(losses):.3f}", flush=True)
        return self


def tidy(line):
    """Settle look-alikes: O or 0, l or 1, S or 5 depends on the rest of the word."""
    def fix(match):
        word = match.group()
        digits = sum(c.isdigit() for c in word)
        letters = sum(c.isalpha() for c in word)
        if digits and digits >= letters:
            return word.translate(str.maketrans("OoIlSB", "001158"))
        if letters > digits > 0 and not re.search(r"A1c|B12|T[34]", word):
            return word.translate(str.maketrans("015", "ols"))
        return word
    return re.sub(r"[A-Za-z0-9]+", fix, line)


def edit_distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def private_cells(lines):
    """Everything after an identifying form label, as (row, first column, end column, type)."""
    found = []
    for r, line in enumerate(lines):
        for m in re.finditer(r"([A-Za-z0-9]{3,10})\s?[:.;]\s*(\S+(?: \S+)*)", line):
            kind = next((v for k, v in FORM.items() if edit_distance(m.group(1).lower(), k) <= (1 if len(k) > 4 else 0)), None)
            if kind:
                found.append((r, m.start(2), m.end(2), kind))
    return found


def read_page(cnn, gray, straighten=True):
    patches, places, grid = cells(gray, straighten)
    lines = [[" "] * grid["columns"] for _ in range(grid["rows"])]
    sure, weak = [], []
    if len(patches):
        p = cnn.forward(patches)[0]
        for (r, c), k, s in zip(places, p.argmax(1), p.max(1)):
            lines[r][c] = CHARS[k]
            sure.append(float(s))
            if s < SURE_CHARACTER:
                weak.append((int(r), int(c)))
    lines = [tidy("".join(line).rstrip()) for line in lines]
    return {**grid, "lines": lines, "private": private_cells(lines), "weak": weak, "confidence": float(np.mean(sure)) if sure else 0.0}


def doubtful(page, row, start, end):
    """True if a number should be checked by a person: a weak character, or a gap where a point may be missing."""
    text = page["lines"][row][start:end]
    return any(r == row and start <= c < end for r, c in page["weak"]) or bool(re.search(r"\d \d", page["lines"][row][start:end + 3])) \
        or not re.search(r"\d\.\d", text)
