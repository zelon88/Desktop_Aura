"""
logo.py: the machine's logo in Desktop-Aura's palette, and the boot splash
made from it.

A logo is a square PNG. Recolor moves its colors into the palette and keeps
its shading: every part of the logo in one band of hues takes one palette
color, as light or dark as it was relative to that part's usual color, and
the gray background takes another. The themed logo is the mark by the host
name on the login screen and the menu button's icon.

A logo with gears (LOGO_GEARS) can turn them. A gear's rings and hole look
the same at any angle, so the logo's own pixels stay there; only the teeth are
drawn again for each angle: their faces lit from the same side whatever the
angle, their sides showing below them, with the same bevel, outline and
shadow as the logo's. splash_frames() makes the boot splash from that: the
logo still, then shaking as its gears break free and spin up, the shaking
settling, the colors moving into the palette, and the gears turning on.

Used by aura-theme.py; numpy, scipy and PIL.
"""

import math
import random

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

LUMA = np.array([0.299, 0.587, 0.114], np.float32)
SUPERSAMPLE = 4          # the teeth are drawn this many times larger, then shrunk: smooth edges
FPS = 25                 # the splash's frames a second (Plymouth redraws 50 times a second)


# ---------------------------------------------------------------------------
# Colors

def load(path):
    """The logo as an RGBA float array, 0..1."""
    return np.asarray(Image.open(path).convert("RGBA")).astype(np.float32) / 255


def to_image(array):
    return Image.fromarray((np.clip(array, 0, 1) * 255 + 0.5).astype(np.uint8))


def _smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _hls_to_rgb(h, l, s):
    """colorsys.hls_to_rgb over arrays; h in 0..1."""
    def channel(n):
        k = (n + h * 12) % 12
        a = s * np.minimum(l, 1 - l)
        return l - a * np.clip(np.minimum(k - 3, 9 - k), -1, 1)
    return np.stack([channel(0), channel(8), channel(4)], -1)


def _hue_saturation(rgb):
    top, bottom = rgb.max(-1), rgb.min(-1)
    spread = top - bottom
    saturation = np.where(top > 1e-6, spread / np.maximum(top, 1e-6), 0)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    d = np.maximum(spread, 1e-6)
    hue = np.where(top == r, ((g - b) / d) % 6, np.where(top == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    return hue, saturation


def _usual(values):
    """The most common of values (0..1): a part's plain face, not its rings or edges."""
    counts, edges = np.histogram(values, bins=100, range=(0, 1))
    counts = ndi.gaussian_filter1d(counts.astype(float), 1.5)
    k = int(np.argmax(counts))
    return float((edges[k] + edges[k + 1]) / 2)


def _hue_weight(hue, low, high):
    return _smoothstep(low - 15, low + 5, hue) * (1 - _smoothstep(high - 5, high + 15, hue))


class Recolor:
    """The logo's colors moved into the palette.

    parts: [((hue from, hue to), (h, s, l))]: each colored part of the logo,
    by its hues (0-360), and the color (hue 0-360, saturation and lightness
    0-1) its usual shade becomes; lighter shades go on toward white, darker
    ones toward black. ground: (h, s, l), the color the gray background's
    usual shade becomes. A part's usual shade is its most common one (its
    plain face), measured on the logo, so the same settings fit it at any size."""

    def __init__(self, logo, parts, ground):
        rgb, alpha = logo[..., :3], logo[..., 3]
        hue, saturation = _hue_saturation(rgb)
        luma = rgb @ LUMA
        opaque = alpha > 0.9
        self.parts = []
        for (low, high), target in parts:
            mine = opaque & (saturation > 0.45) & (_hue_weight(hue, low, high) > 0.99)
            usual = _usual(luma[mine]) if mine.any() else 0.6
            self.parts.append(((low, high), usual, target))
        gray = opaque & (rgb.max(-1) - rgb.min(-1) < 0.06)
        self.ground_usual = _usual(luma[gray]) if gray.any() else 0.2
        self.ground = ground

    def __call__(self, rgb):
        hue, _ = _hue_saturation(rgb)
        luma = rgb @ LUMA
        # Colored or gray by chroma, not saturation: a pale highlight on a
        # colored part has little saturation but still far more chroma than
        # the gray around it.
        colored = _smoothstep(0.07, 0.15, rgb.max(-1) - rgb.min(-1))[..., None]
        weights = [_hue_weight(hue, low, high) for (low, high), _, _ in self.parts]
        total = np.maximum(sum(weights), 1e-6) if weights else np.ones_like(luma)
        # A colored pixel in none of the parts' hues is taken as gray; one
        # between two parts takes their colors in proportion.
        colored = colored * _smoothstep(0, 0.2, total)[..., None] if weights else colored * 0
        part = np.zeros_like(rgb)
        for weight, (_, usual, (h, s, l)) in zip(weights, self.parts):
            ratio = luma / usual
            light = np.where(ratio > 1, l + (0.96 - l) * np.clip((ratio - 1) * 2.2, 0, 1), l * ratio)
            part += _hls_to_rgb(np.full_like(light, h / 360), np.clip(light, 0, 1),
                                np.full_like(light, s)) * (weight / total)[..., None]
        h, s, l = self.ground
        light = np.clip(luma / self.ground_usual * l, 0, 1)
        ground = _hls_to_rgb(np.full_like(light, h / 360), light, np.full_like(light, s))
        return part * colored + ground * (1 - colored)

    def logo(self, logo):
        return np.dstack([self(logo[..., :3]), logo[..., 3]])


# ---------------------------------------------------------------------------
# Gears

class Gears:
    """A logo whose gears turn. gears: one dict each, in the logo's pixels:
    center (x, y), teeth, tip and root (radii), tip_width and root_width
    (each tooth's half-width at its tip and root, in degrees), tooth (the angle
    of one tooth's middle, 0 = to the right, clockwise), side (#rrggbb, the
    color of its sides where they face down). depth: (x, y), how far the
    gears' sides show below their faces. A later gear is drawn over an
    earlier one."""

    def __init__(self, logo, gears, depth):
        self.logo = logo
        self.rgb, self.alpha = logo[..., :3], logo[..., 3]
        self.h, self.w = self.alpha.shape
        self.gears = [dict(g) for g in gears]
        self.depth = np.array(depth, float)
        yy, xx = np.mgrid[:self.h, :self.w].astype(np.float32)
        inside = ndi.binary_erosion(self.alpha > 0.98, iterations=6)
        anywhere = np.zeros((self.h, self.w), bool)
        self.band = np.zeros((self.h, self.w), np.float32)
        needed = ("center", "teeth", "tip", "root", "tip_width", "root_width", "tooth", "side")
        for g in self.gears:
            missing = [key for key in needed if key not in g]
            if missing:
                raise ValueError(f"a gear needs {', '.join(needed)}; the one at "
                                 f"{g.get('center', '?')} has no {', '.join(missing)}")
            r = np.hypot(xx - g["center"][0], yy - g["center"][1])
            # The face just inside the teeth is plain: its light, as a gradient.
            face = inside & (r > g["root"] - 22) & (r < g["root"] - 6)
            if face.sum() < 50:
                raise ValueError(f"gear at {g['center']}: too little of its face shows to match its color")
            fit = np.linalg.lstsq(np.c_[np.ones(face.sum()), xx[face], yy[face]], self.rgb[face], rcond=None)[0]
            g["face"] = (fit[0] + xx[..., None] * fit[1] + yy[..., None] * fit[2]).astype(np.float32)
            mean = self.rgb[face].mean(0)
            g["bevel"] = mean + (1 - mean) * 0.45
            g["side_rgb"] = np.array([int(g["side"][k:k + 2], 16) for k in (1, 3, 5)], float) / 255
            anywhere |= r < g["tip"] + 16
            # Where this gear's teeth can be, at any angle, with their sides and shadow.
            self.band = np.maximum(self.band, np.clip((r - (g["root"] - 18)) / 6, 0, 1)
                                   * np.clip(((g["tip"] + abs(self.depth[1]) + 20) - r) / 6, 0, 1))
        # The background where the teeth turn: a smooth fit to the rest of it ...
        luma = self.rgb @ LUMA
        ground = inside & ~anywhere & (luma < 0.4)

        def terms(x, y):
            return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], -1)
        fit = np.linalg.lstsq(terms(xx[ground], yy[ground]), self.rgb[ground], rcond=None)[0]
        self.ground = (terms(xx, yy) @ fit).astype(np.float32)
        # ... and its rim: how the edge of the logo's shape shades it, side by side.
        edge = ndi.distance_transform_edt(self.alpha > 0.5)
        near = (edge < 10) & (self.alpha > 0.5)
        cx, cy = (self.w - 1) / 2, (self.h - 1) / 2
        side = np.where(np.abs(xx - cx) > np.abs(yy - cy), np.where(xx > cx, 1, 3), np.where(yy > cy, 2, 0))
        residue = self.rgb - self.ground
        self.rim = np.zeros_like(self.rgb)
        for s in range(4):
            for d in range(10):
                ring = near & (side == s) & (np.floor(edge) == d)
                sample = ring & ~anywhere
                if sample.sum() > 5:
                    self.rim[ring] = np.median(residue[sample], 0)
        self.outline = np.array([0x16, 0x19, 0x1c], np.float32) / 255

    def outline_points(self, g, angle):
        cx, cy = g["center"]
        step = 360 / g["teeth"]
        points = []
        for k in range(g["teeth"]):
            middle = g["tooth"] + angle + k * step
            for r, a in ((g["root"], middle - g["root_width"]), (g["tip"], middle - g["tip_width"]),
                         (g["tip"], middle + g["tip_width"]), (g["root"], middle + g["root_width"])):
                points.append((cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))))
            for a in np.linspace(middle + g["root_width"], middle + step - g["root_width"], 8)[1:-1]:
                points.append((cx + g["root"] * math.cos(math.radians(a)), cy + g["root"] * math.sin(math.radians(a))))
        return np.array(points)

    def _canvas(self, mode):
        return Image.new(mode, (self.w * SUPERSAMPLE, self.h * SUPERSAMPLE), 0)

    def _shrink(self, image):
        return np.asarray(image.resize((self.w, self.h), Image.BOX)).astype(np.float32) / 255

    def _sides(self, g, points):
        """The gear's sides where they show: one quad per edge facing down,
        shaded by which way it faces, nearest drawn last."""
        color, cover = self._canvas("RGB"), self._canvas("L")
        draw_color, draw_cover = ImageDraw.Draw(color), ImageDraw.Draw(cover)
        quads = []
        for p, q in zip(points, np.roll(points, -1, 0)):
            ex, ey = q - p
            length = math.hypot(ex, ey) or 1
            nx, ny = ey / length, -ex / length          # outward: the outline runs clockwise
            if nx * self.depth[0] + ny * self.depth[1] <= 0:
                continue
            shade = 0.78 + 0.22 * math.cos(math.atan2(ny, nx) - math.radians(85))
            rgb = tuple(int(255 * min(1.0, c * shade)) for c in g["side_rgb"])
            quads.append((max(p[1], q[1]), [p, q, q + self.depth, p + self.depth], rgb))
        quads.sort(key=lambda quad: quad[0])
        for _, quad, rgb in quads:
            corners = [(x * SUPERSAMPLE, y * SUPERSAMPLE) for x, y in quad]
            draw_color.polygon(corners, fill=rgb)
            draw_cover.polygon(corners, fill=255)
        return self._shrink(color), self._shrink(cover)

    def _teeth(self, angles):
        out = self.ground.copy()
        for g, angle in zip(self.gears, angles):
            points = self.outline_points(g, angle)
            side, side_cover = self._sides(g, points)
            face = self._canvas("L")
            ImageDraw.Draw(face).polygon([(x * SUPERSAMPLE, y * SUPERSAMPLE) for x, y in points], fill=255)
            face = self._shrink(face)
            whole = np.maximum(face, side_cover)
            shadow = ndi.gaussian_filter(ndi.shift(whole, (3.0, -1.0), order=1), 3.5)
            out = out * (1 - 0.62 * shadow[..., None])
            line = ndi.gaussian_filter(ndi.grey_dilation(whole, size=(3, 3)), 0.5)
            out = out * (1 - line[..., None]) + self.outline * line[..., None]
            side = side / np.maximum(side_cover[..., None], 1e-4)
            out = out * (1 - side_cover[..., None]) + side * side_cover[..., None]
            inner = ndi.gaussian_filter(ndi.grey_erosion(face, footprint=np.ones((4, 4))), 0.6)
            edge = np.clip(face - inner, 0, 1)[..., None]
            top = g["face"] * (1 - 0.7 * edge) + g["bevel"] * 0.7 * edge
            out = out * (1 - face[..., None]) + np.clip(top, 0, 1) * face[..., None]
        return np.clip(out + self.rim, 0, 1)

    def render(self, angles):
        """The logo (RGBA) with each gear turned by its angle (degrees, clockwise)."""
        band = self.band[..., None]
        rgb = self.rgb * (1 - band) + self._teeth(angles) * band
        return np.dstack([rgb, self.alpha])

    def clashes(self):
        """How many pixels the first two gears' faces overlap, at worst, over a
        tooth's turn (the second turning the other way): 0 when they mesh."""
        if len(self.gears) < 2:
            return 0
        a, b = self.gears[:2]
        worst = 0.0
        for angle in np.arange(0, 360 / a["teeth"], 0.5):
            masks = []
            for g, turn in ((a, angle), (b, -angle * a["teeth"] / b["teeth"])):
                image = self._canvas("L")
                ImageDraw.Draw(image).polygon([(x * SUPERSAMPLE, y * SUPERSAMPLE)
                                               for x, y in self.outline_points(g, turn)], fill=255)
                masks.append(self._shrink(image))
            worst = max(worst, float((masks[0] * masks[1]).sum()))
        return worst


# ---------------------------------------------------------------------------
# The boot splash

def _place(logo, size, canvas, dx=0.0, dy=0.0, tilt=0.0):
    """The logo, shrunk to size, turned by tilt degrees and moved (dx, dy)
    pixels, in the middle of a transparent canvas x canvas square."""
    # Premultiplied, so the transparent edge doesn't bleed dark into the resampling.
    array = np.array(logo, np.float32)
    array[..., :3] *= array[..., 3:]
    image = to_image(array).resize((size, size), Image.LANCZOS)
    t = math.radians(tilt)
    c, s = math.cos(t), math.sin(t)
    center, mid = (canvas - 1) / 2, (size - 1) / 2
    # Output pixel u takes the logo's pixel at R(-tilt)·(u - center - d) + mid.
    a, b, d, e = c, s, -s, c
    ox = mid - a * (center + dx) - b * (center + dy)
    oy = mid - d * (center + dx) - e * (center + dy)
    out = image.transform((canvas, canvas), Image.AFFINE, (a, b, ox, d, e, oy), Image.BICUBIC)
    array = np.asarray(out).astype(np.float32) / 255
    alpha = array[..., 3:]
    array[..., :3] = np.where(alpha > 1e-4, array[..., :3] / np.maximum(alpha, 1e-4), 0)
    return Image.fromarray((np.clip(array, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")


def splash_frames(logo, recolor, gears=None, size=288, still=0.6, shake=1.2, settle=0.6, fade=0.8,
                  speed=30.0, peak=110.0, seed=7):
    """The boot splash's frames (PIL RGBA images, canvas size + room to
    shake) and how many of them play once before the rest loop.

    Frame 0 is the logo itself, held still for `still` seconds (by the
    script); then `shake` seconds of shaking while its gears shudder and
    break free, spinning up to `peak` degrees a second; `settle` seconds of
    the shaking dying down and the gears slowing to `speed`; `fade` seconds
    of the colors moving into the palette; then one tooth's turn at `speed`,
    in the palette, which loops. Without gears, the logo shakes and fades but
    nothing turns, and the loop is the last frame."""
    canvas = size + 2 * round(size * 0.055)
    themed = recolor.logo
    rng = random.Random(seed)
    if gears:
        first = gears.gears[0]
        ratios = [first["teeth"] / g["teeth"] * (-1) ** k for k, g in enumerate(gears.gears)]
        tooth = 360 / first["teeth"]

    def angles(theta):
        return [theta * r for r in ratios]

    frames = [_place(logo, size, canvas)]
    reach = round(size * 0.03)     # how far the logo shakes, in pixels of the frame
    theta, dt = 0.0, 1 / FPS
    total = round((shake + settle + fade) * FPS)
    for k in range(1, total + 1):
        t = k * dt
        # The shaking: a hard buzz, side to side and up and down, a little tilt.
        if t < shake:
            amount = min(1.0, t / 0.25) * (0.6 if t < shake * 0.3 else 1.0)
        else:
            amount = math.exp(-(t - shake) / max(settle, 1e-3) * 4.5)
        sign = -1 if k % 2 else 1
        dx = amount * reach * (0.7 * sign + 0.3 * rng.uniform(-1, 1))
        dy = amount * reach * (0.5 * -sign * (k % 3 - 1) + 0.4 * rng.uniform(-1, 1))
        tilt = amount * 1.2 * rng.uniform(-1, 1)
        # The gears: a shudder, then they break free and spin up, then ease to speed.
        if t < shake * 0.3:
            # about 9 twitches a second, a whole number of them, so it ends at rest
            twitches = max(1, round(9 * shake * 0.3))
            turn = 1.5 * math.sin(2 * math.pi * twitches * t / (shake * 0.3)) * (t / (shake * 0.3))
        else:
            if t < shake:
                u = (t - shake * 0.3) / (shake * 0.7)
                omega = peak * u * u
            else:
                omega = speed + (peak - speed) * math.exp(-(t - shake) / max(settle, 1e-3) * 3.5)
                if t >= shake + settle:
                    omega = speed
            theta += omega * dt
            turn = theta
        if gears:
            picture = gears.render(angles(turn))
            # The first frames move from the logo itself to the turning one, under the shaking.
            blend = min(1.0, k / 5)
            picture = logo * (1 - blend) + picture * blend
        else:
            picture = logo
        # The colors move into the palette.
        if t > shake + settle:
            u = min(1.0, (t - shake - settle) / max(fade, 1e-3))
            u = u * u * (3 - 2 * u)
            picture = picture * (1 - u) + themed(picture) * u
        frames.append(_place(picture, size, canvas, dx, dy, tilt))
    intro = len(frames)
    if gears:
        # One tooth's turn at speed, in the palette: it loops seamlessly.
        steps = max(2, round(tooth / speed * FPS))
        for k in range(1, steps + 1):
            frames.append(_place(themed(gears.render(angles(theta + k * tooth / steps))), size, canvas))
    else:
        frames.append(frames[-1])
    return frames, intro
