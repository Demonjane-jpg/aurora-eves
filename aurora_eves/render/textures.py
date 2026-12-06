"""Procedural GPU textures: seamless periodic multi-channel noise and ASCII stipple atlas."""

from __future__ import annotations

import moderngl
import numpy as np


def _periodic_value_noise(size: int, freq: int, rng: np.random.Generator) -> np.ndarray:
    """Generate a seamless tileable 2D smooth value-noise grid of shape (size, size) in [0, 1]."""
    grid = rng.random((freq, freq), dtype=np.float32)
    coords = np.linspace(0.0, float(freq), size, endpoint=False, dtype=np.float32)
    ix0 = np.floor(coords).astype(np.int32) % freq
    ix1 = (ix0 + 1) % freq
    fx = coords - np.floor(coords)
    sx = fx * fx * (3.0 - 2.0 * fx)

    # Bilinear interpolation with periodic wrap
    g00 = grid[ix0[:, None], ix0[None, :]]
    g10 = grid[ix0[:, None], ix1[None, :]]
    g01 = grid[ix1[:, None], ix0[None, :]]
    g11 = grid[ix1[:, None], ix1[None, :]]

    wx = sx[None, :]
    wy = sx[:, None]
    top = g00 * (1.0 - wx) + g10 * wx
    bot = g01 * (1.0 - wx) + g11 * wx
    return (top * (1.0 - wy) + bot * wy).astype(np.float32)


def _periodic_fbm(size: int, base_freqs: tuple[int, ...], weights: tuple[float, ...], seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), dtype=np.float32)
    w_sum = 0.0
    for freq, w in zip(base_freqs, weights):
        acc += w * _periodic_value_noise(size, freq, rng)
        w_sum += w
    acc /= max(w_sum, 1e-6)
    # Normalize contrast gently into [0, 1]
    lo = float(np.min(acc))
    hi = float(np.max(acc))
    if hi > lo + 1e-5:
        acc = (acc - lo) / (hi - lo)
    return np.clip(acc, 0.0, 1.0)


def build_periodic_noise_texture(ctx: moderngl.Context, size: int = 512) -> moderngl.Texture:
    """Build a 4-channel seamless periodic noise texture for aurora rays, water, and shimmer."""
    # R: fine high-frequency vertical ray streaks (stretched horizontally, smoother vertically)
    r_ch = _periodic_fbm(size, (16, 32, 64, 128), (0.25, 0.35, 0.25, 0.15), seed=101)
    # G: medium organic curtain swells and coarse ray ribbons
    g_ch = _periodic_fbm(size, (4, 8, 16, 32), (0.35, 0.35, 0.20, 0.10), seed=202)
    # B: broad soft fBm for water wave undulations & atmospheric mist
    b_ch = _periodic_fbm(size, (3, 6, 12, 24), (0.45, 0.30, 0.15, 0.10), seed=303)
    # A: crisp high-frequency shimmer / water glint noise
    a_ch = _periodic_fbm(size, (24, 48, 96, 192), (0.20, 0.30, 0.30, 0.20), seed=404)

    rgba = np.stack([r_ch, g_ch, b_ch, a_ch], axis=-1)
    u8 = np.clip(rgba * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)

    tex = ctx.texture((size, size), 4, u8.tobytes())
    tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
    tex.repeat_x = True
    tex.repeat_y = True
    return tex


# 10 density micro-glyphs (6x10 pixels each) representing ' .,:;-=+*#'
# Pure abstract pixel-stipple geometry — no readable text or code.
_GLYPH_PATTERNS: tuple[tuple[str, ...], ...] = (
    (  # 0: empty
        "......",
        "......",
        "......",
        "......",
        "......",
        "......",
        "......",
        "......",
        "......",
        "......",
    ),
    (  # 1: '.'
        "......",
        "......",
        "......",
        "......",
        "......",
        "......",
        "......",
        "..##..",
        "..##..",
        "......",
    ),
    (  # 2: ','
        "......",
        "......",
        "......",
        "......",
        "......",
        "......",
        "..##..",
        "..##..",
        ".#....",
        "......",
    ),
    (  # 3: ':'
        "......",
        "......",
        "..##..",
        "..##..",
        "......",
        "......",
        "..##..",
        "..##..",
        "......",
        "......",
    ),
    (  # 4: ';'
        "......",
        "......",
        "..##..",
        "..##..",
        "......",
        "......",
        "..##..",
        "..##..",
        ".#....",
        "......",
    ),
    (  # 5: '-'
        "......",
        "......",
        "......",
        "......",
        ".####.",
        ".####.",
        "......",
        "......",
        "......",
        "......",
    ),
    (  # 6: '='
        "......",
        "......",
        "......",
        ".####.",
        "......",
        "......",
        ".####.",
        "......",
        "......",
        "......",
    ),
    (  # 7: '+'
        "......",
        "......",
        "..##..",
        "..##..",
        "######",
        "######",
        "..##..",
        "..##..",
        "......",
        "......",
    ),
    (  # 8: '*'
        "......",
        ".#..#.",
        "..##..",
        "######",
        "..##..",
        "######",
        "..##..",
        ".#..#.",
        "......",
        "......",
    ),
    (  # 9: '#'
        "......",
        ".#..#.",
        "######",
        ".#..#.",
        ".#..#.",
        "######",
        ".#..#.",
        "######",
        ".#..#.",
        "......",
    ),
)


def build_ascii_stipple_atlas(ctx: moderngl.Context) -> moderngl.Texture:
    """Build a 60x10 single-channel density micro-glyph atlas for optional ascii_stipple mode."""
    glyph_w, glyph_h = 6, 10
    n_glyphs = len(_GLYPH_PATTERNS)
    atlas = np.zeros((glyph_h, glyph_w * n_glyphs), dtype=np.uint8)
    for g_idx, rows in enumerate(_GLYPH_PATTERNS):
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch == "#":
                    atlas[glyph_h - 1 - y, g_idx * glyph_w + x] = 255
    tex = ctx.texture((glyph_w * n_glyphs, glyph_h), 1, atlas.tobytes())
    tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
    tex.repeat_x = False
    tex.repeat_y = False
    return tex
