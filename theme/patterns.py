"""
Wallpaper patterns for Desktop-Aura's design system: thin lines and marks in
the accent color on the theme's dark surfaces, drawn at a monitor's own
resolution. No pictures, no scenery: grids, contour lines, hexagons, circuit
traces, halftone dots and flowing lines.

    render(name, width, height, palette, seed) -> PIL.Image (RGB)

palette: {"bg": (r, g, b), "edge": (r, g, b), "accent": (r, g, b),
          "strong": (r, g, b)}, 0-255. Every pattern is the same recipe: a
background that darkens toward the edges, a faint glow, the pattern's lines
at low strength, and a touch of noise so the dark gradients don't band.
"""

import math

import numpy as np
from PIL import Image, ImageDraw

# Each pattern's look in a word, for --list.
PATTERNS = {
    "grid": "a blueprint grid, with brighter major lines and marks where they cross",
    "contour": "topographic contour lines, every fifth one brighter",
    "hex": "a honeycomb of thin hexagons, some cells lit",
    "circuit": "circuit-board traces, with 45° bends and pads at the ends",
    "halftone": "a field of dots that swell and shrink in slow waves",
    "flow": "rows of fine lines rippling like a signal trace",
}


def noise(width, height, rng, scale, octaves=4, clip=True):
    """Smooth fractal noise, about 0..1 (exactly, with clip), features about
    scale pixels across."""
    total = np.zeros((height, width), np.float32)
    amplitude, weight = 1.0, 0.0
    for octave in range(octaves):
        cell = max(2.0, scale / (2 ** octave))
        gw, gh = int(width / cell) + 3, int(height / cell) + 3
        grid = Image.fromarray(rng.random((gh, gw)).astype(np.float32), "F")
        layer = grid.resize((int(gw * cell), int(gh * cell)), Image.BICUBIC)
        ox, oy = rng.integers(0, int(cell)), rng.integers(0, int(cell))
        total += amplitude * np.asarray(layer, np.float32)[oy:oy + height, ox:ox + width]
        weight += amplitude
        amplitude *= 0.5
    total /= weight
    low, high = np.percentile(total, 1), np.percentile(total, 99)
    total = (total - low) / max(1e-6, high - low)
    return np.clip(total, 0, 1) if clip else total


def coords(width, height):
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    return x, y


def base(width, height, palette, rng):
    """The background: bg in the middle, edge at the corners, a faint glow."""
    x, y = coords(width, height)
    cx, cy = width / 2, height / 2
    r = np.sqrt(((x - cx) / (width / 2)) ** 2 + ((y - cy) / (height / 2)) ** 2) / math.sqrt(2)
    vignette = np.clip(r, 0, 1) ** 1.6
    bg, edge = np.array(palette["bg"], np.float32), np.array(palette["edge"], np.float32)
    image = bg * (1 - vignette[..., None]) + edge * vignette[..., None]
    gx, gy = width * rng.uniform(0.25, 0.75), height * rng.uniform(0.2, 0.5)
    glow = np.exp(-(((x - gx) / (width * 0.45)) ** 2 + ((y - gy) / (height * 0.55)) ** 2))
    accent = np.array(palette["accent"], np.float32)
    image += (accent - image) * (glow * 0.05)[..., None]
    return image, vignette


def blend(image, mask, color, strength):
    """Lay color over image where mask (0..1) is, at strength."""
    color = np.array(color, np.float32)
    amount = np.clip(mask * strength, 0, 1)[..., None]
    return image + (color - image) * amount


def finish(image, vignette, rng):
    image = image + rng.uniform(-0.6, 0.6, image.shape[:2])[..., None]  # dither
    return Image.fromarray(np.clip(np.round(image), 0, 255).astype(np.uint8), "RGB")


def line_mask(distance, width=0.75):
    """An anti-aliased line from a distance field in pixels."""
    return np.clip(1 - np.abs(distance) / width + 0.5, 0, 1)


def fade(vignette, keep=0.35):
    """Patterns fade a little toward the edges, where the background darkens."""
    return 1 - vignette * (1 - keep)


# ---------------------------------------------------------------------------

def grid(width, height, palette, rng):
    image, vignette = base(width, height, palette, rng)
    x, y = coords(width, height)
    cell = 32
    major = cell * 8
    ox, oy = (width % major) / 2, (height % major) / 2
    dx = (x - ox) % cell
    dy = (y - oy) % cell
    minor = np.maximum(line_mask(np.minimum(dx, cell - dx)), line_mask(np.minimum(dy, cell - dy)))
    mx, my = (x - ox) % major, (y - oy) % major
    majors = np.maximum(line_mask(np.minimum(mx, major - mx)), line_mask(np.minimum(my, major - my)))
    f = fade(vignette)
    image = blend(image, minor * f, palette["accent"], 0.07)
    image = blend(image, majors * f, palette["accent"], 0.13)
    # Small crosses where major lines meet.
    cross_x = np.minimum(mx, major - mx)
    cross_y = np.minimum(my, major - my)
    arm = 7
    cross = np.maximum(line_mask(cross_x, 0.9) * (cross_y <= arm), line_mask(cross_y, 0.9) * (cross_x <= arm))
    image = blend(image, cross * f, palette["strong"], 0.45)
    # A few lit cells, in clusters.
    field = noise(width, height, rng, 420, 3)
    cx, cy = ((x - ox) // cell), ((y - oy) // cell)
    pick = (np.sin(cx * 12.9898 + cy * 78.233) * 43758.5453) % 1
    centers = field[np.clip((cy * cell + oy + cell / 2).astype(int), 0, height - 1),
                    np.clip((cx * cell + ox + cell / 2).astype(int), 0, width - 1)]
    lit = (pick > 0.93) & (centers > 0.62) & (minor < 0.5)
    image = blend(image, lit.astype(np.float32) * f, palette["accent"], 0.06)
    return finish(image, vignette, rng)


def contour(width, height, palette, rng):
    image, vignette = base(width, height, palette, rng)
    field = noise(width, height, rng, max(width, height) / 2.2, 5, clip=False) * 22
    gy, gx = np.gradient(field)
    slope = np.maximum(np.sqrt(gx * gx + gy * gy), 0.02)
    nearest = np.round(field)
    distance = np.abs(field - nearest) / slope  # pixels to the nearest contour
    lines = line_mask(distance, 0.6)
    index = nearest.astype(np.int32) % 5 == 0
    f = fade(vignette)
    image = blend(image, lines * (~index) * f, palette["accent"], 0.13)
    image = blend(image, lines * index * f, palette["strong"], 0.32)
    return finish(image, vignette, rng)


def hex(width, height, palette, rng):
    image, vignette = base(width, height, palette, rng)
    x, y = coords(width, height)
    size = 26.0  # center to corner
    # Pointy-top hexagons: axial coordinates, rounded to the nearest cell.
    q = (math.sqrt(3) / 3 * x - y / 3) / size
    r = (2 / 3 * y) / size
    s = -q - r
    rq, rr, rs = np.round(q), np.round(r), np.round(s)
    dq, dr, ds = np.abs(rq - q), np.abs(rr - r), np.abs(rs - s)
    fix_q = (dq > dr) & (dq > ds)
    fix_r = ~fix_q & (dr > ds)
    rq = np.where(fix_q, -rr - rs, rq)
    rr = np.where(fix_r, -rq - rs, rr)
    # Distance from the cell's center to the pixel, in the hexagon's own metric.
    cx = size * math.sqrt(3) * (rq + rr / 2)
    cy = size * 1.5 * rr
    px, py = np.abs(x - cx), np.abs(y - cy)
    inner = size * math.sqrt(3) / 2  # center to edge
    hexdist = np.maximum(px, px * 0.5 + py * math.sqrt(3) / 2)
    edge = line_mask(inner - hexdist, 0.7)
    f = fade(vignette)
    image = blend(image, edge * f, palette["accent"], 0.10)
    field = noise(width, height, rng, 380, 3)
    field = field[np.clip(cy.astype(int), 0, height - 1), np.clip(cx.astype(int), 0, width - 1)]
    pick = (np.sin(rq * 12.9898 + rr * 78.233) * 43758.5453) % 1
    lit = ((pick > 0.82) & (field > 0.58)).astype(np.float32)
    image = blend(image, lit * (hexdist < inner - 2.5) * f, palette["accent"], 0.07)
    bright = ((pick > 0.985) & (field > 0.45)).astype(np.float32)
    image = blend(image, bright * edge * f, palette["strong"], 0.55)
    return finish(image, vignette, rng)


def circuit(width, height, palette, rng):
    image, vignette = base(width, height, palette, rng)
    scale = 3
    pitch = 16
    cols, rows = width // pitch + 2, height // pitch + 2
    used = np.zeros((rows, cols), bool)
    traces = Image.new("L", (width * scale, height * scale), 0)
    pads = Image.new("L", (width * scale, height * scale), 0)
    draw, pad_draw = ImageDraw.Draw(traces), ImageDraw.Draw(pads)
    steps = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
    density = noise(cols, rows, rng, 14, 3)

    def point(c, r):
        return (c * pitch - pitch / 2) * scale, (r * pitch - pitch / 2) * scale

    for _ in range(int(cols * rows * 0.05)):
        c, r = int(rng.integers(0, cols)), int(rng.integers(0, rows))
        if used[r, c] or rng.random() > density[r, c] * 1.3:
            continue
        direction = int(rng.integers(0, 4)) * 2  # start straight
        path = [(c, r)]
        used[r, c] = True
        for _ in range(int(rng.integers(4, 46))):
            if rng.random() < 0.18:
                direction = (direction + (1 if rng.random() < 0.5 else -1)) % 8
            dc, dr = steps[direction]
            nc, nr = c + dc, r + dr
            if not (0 <= nc < cols and 0 <= nr < rows) or used[nr, nc]:
                break
            c, r = nc, nr
            used[r, c] = True
            path.append((c, r))
        if len(path) < 4:
            continue
        draw.line([point(*p) for p in path], fill=255, width=int(1.3 * scale), joint="curve")
        for end in (path[0], path[-1]):
            px, py = point(*end)
            radius = 3.2 * scale
            pad_draw.ellipse([px - radius, py - radius, px + radius, py + radius], outline=255,
                             width=int(1.3 * scale))
    trace_mask = np.asarray(traces.resize((width, height), Image.LANCZOS), np.float32) / 255
    pad_mask = np.asarray(pads.resize((width, height), Image.LANCZOS), np.float32) / 255
    f = fade(vignette)
    image = blend(image, trace_mask * f, palette["accent"], 0.16)
    image = blend(image, pad_mask * f, palette["strong"], 0.40)
    return finish(image, vignette, rng)


def halftone(width, height, palette, rng):
    image, vignette = base(width, height, palette, rng)
    x, y = coords(width, height)
    spacing = 12.0
    field = noise(width, height, rng, max(width, height) / 3, 4)
    # Rows offset by half a step: a triangular lattice.
    row = np.round(y / (spacing * 0.866))
    cy = row * spacing * 0.866
    shift = (row % 2) * spacing / 2
    cx = np.round((x - shift) / spacing) * spacing + shift
    distance = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)
    radius = 0.35 + 4.0 * field ** 1.8
    dots = np.clip(radius - distance + 0.5, 0, 1)
    f = fade(vignette)
    image = blend(image, dots * f, palette["accent"], 0.30)
    return finish(image, vignette, rng)


def flow(width, height, palette, rng):
    image, vignette = base(width, height, palette, rng)
    scale = 3
    canvas = Image.new("L", (width * scale, height * scale), 0)
    draw = ImageDraw.Draw(canvas)
    field = noise(width // 4 + 2, height // 4 + 2, rng, 90, 4)
    gap = 14
    xs = np.arange(0, width + 8, 4)
    for y0 in range(-gap * 4, height + gap * 4, gap):
        row = min(field.shape[0] - 1, max(0, (y0 + gap * 4) // 4 % field.shape[0]))
        heights = np.array([field[row, min(field.shape[1] - 1, int(xv) // 4)] for xv in xs])
        envelope = np.exp(-((xs - width * 0.5) / (width * 0.38)) ** 2)
        ys = y0 - (heights - 0.5) * 90 * envelope
        draw.line([(float(xv) * scale, float(yv) * scale) for xv, yv in zip(xs, ys)], fill=255,
                  width=int(1.0 * scale), joint="curve")
    mask = np.asarray(canvas.resize((width, height), Image.LANCZOS), np.float32) / 255
    f = fade(vignette, 0.25)
    image = blend(image, mask * f, palette["accent"], 0.30)
    return finish(image, vignette, rng)


RENDERERS = {"grid": grid, "contour": contour, "hex": hex, "circuit": circuit,
             "halftone": halftone, "flow": flow}


def render(name, width, height, palette, seed=1):
    if name not in RENDERERS:
        raise ValueError(f"no pattern {name!r}: there are {', '.join(RENDERERS)}")
    rng = np.random.default_rng(seed)
    return RENDERERS[name](width, height, palette, rng)
