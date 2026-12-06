"""Headless offscreen GPU rendering for CLI frame export and automated visual tests."""

from __future__ import annotations

from pathlib import Path

import moderngl
import numpy as np
from PIL import Image

from aurora_eves.audio.analyzer import preset_metrics
from aurora_eves.config.settings import AppSettings
from aurora_eves.render.renderer import AuroraRenderer
from aurora_eves.render.simulation import SceneSimulation


def render_frame_array(
    width: int = 1280,
    height: int = 720,
    time_sec: float = 4.0,
    settings: AppSettings | None = None,
    audio_preset: str = "silent",
    ripple_point: tuple[float, float] | None = None,
) -> np.ndarray:
    """Render a deterministic frame offscreen on the GPU and return an (H, W, 4) uint8 RGBA array."""
    cfg = settings or AppSettings().validate()
    audio = preset_metrics(audio_preset)
    sim = SceneSimulation(seed=1805)
    sim.seek_to(time_sec, cfg, audio)
    if ripple_point is not None:
        sim.add_water_ripple(ripple_point[0], ripple_point[1], strength=1.5)
        sim.step(0.35, cfg, audio)

    ctx = moderngl.create_standalone_context(require=330)
    renderer = AuroraRenderer(ctx)
    tex = ctx.texture((width, height), 4)
    fbo = ctx.framebuffer(color_attachments=[tex])
    try:
        renderer.render(
            target_fbo=fbo,
            phys_w=width,
            phys_h=height,
            settings=cfg,
            sim=sim,
            audio=audio,
            span_slice=(0.0, 1.0),
        )
        raw = fbo.read(components=4)
        arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
        # Flip vertically from OpenGL bottom-up origin to image top-down origin
        return np.flipud(arr).copy()
    finally:
        fbo.release()
        tex.release()
        renderer.release()
        ctx.release()


def render_frame_to_png(
    output_path: Path,
    width: int = 1280,
    height: int = 720,
    time_sec: float = 4.0,
    settings: AppSettings | None = None,
    audio_preset: str = "silent",
) -> Path:
    """Render a deterministic frame offscreen and save it as a PNG file."""
    arr = render_frame_array(
        width=width,
        height=height,
        time_sec=time_sec,
        settings=settings,
        audio_preset=audio_preset,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, mode="RGBA").save(output_path)
    return output_path
