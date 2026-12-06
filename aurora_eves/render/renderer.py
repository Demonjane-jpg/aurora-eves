"""Multi-pass ModernGL shader pipeline rendering the aurora, sky, landscape, water, and retro pass."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import moderngl

from aurora_eves.audio.analyzer import AudioMetrics
from aurora_eves.config.settings import AppSettings, hex_to_rgb_float
from aurora_eves.render.simulation import (
    MAX_RIPPLES,
    MAX_SHOOTING_STARS,
    MAX_SURGES,
    NUM_CURTAINS,
    SceneSimulation,
)
from aurora_eves.render.textures import build_ascii_stipple_atlas, build_periodic_noise_texture

SHADERS_DIR = Path(__file__).resolve().parent / "shaders"
STRIPS_PER_CURTAIN = 360

_RETRO_MODE_MAP = {
    "pixel": 0,
    "ascii_stipple": 1,
    "crt_soft": 2,
    "smooth": 3,
}


@dataclass
class _RenderTargets:
    phys_w: int
    phys_h: int
    virt_w: int
    virt_h: int
    aurora_tex: moderngl.Texture
    aurora_fbo: moderngl.Framebuffer
    tight_a_tex: moderngl.Texture
    tight_a_fbo: moderngl.Framebuffer
    tight_b_tex: moderngl.Texture
    tight_b_fbo: moderngl.Framebuffer
    wide_a_tex: moderngl.Texture
    wide_a_fbo: moderngl.Framebuffer
    wide_b_tex: moderngl.Texture
    wide_b_fbo: moderngl.Framebuffer
    sky_tex: moderngl.Texture
    sky_fbo: moderngl.Framebuffer
    water_tex: moderngl.Texture
    water_fbo: moderngl.Framebuffer

    def release(self) -> None:
        for obj in (
            self.aurora_fbo,
            self.aurora_tex,
            self.tight_a_fbo,
            self.tight_a_tex,
            self.tight_b_fbo,
            self.tight_b_tex,
            self.wide_a_fbo,
            self.wide_a_tex,
            self.wide_b_fbo,
            self.wide_b_tex,
            self.sky_fbo,
            self.sky_tex,
            self.water_fbo,
            self.water_tex,
        ):
            try:
                obj.release()
            except Exception:
                pass


def _set_uniform(prog: moderngl.Program, name: str, value) -> None:
    if name in prog:
        prog[name].value = value


def _compute_virtual_size(phys_w: int, phys_h: int, retro_style: str, pixel_size: float) -> tuple[int, int]:
    phys_w = max(16, int(phys_w))
    phys_h = max(16, int(phys_h))
    if retro_style == "smooth":
        return phys_w, phys_h
    ref_h = 1080.0 if phys_h >= 1080 else float(phys_h)
    min_h = min(180, phys_h)
    virt_h = max(min_h, min(phys_h, int(round(ref_h / max(1.0, float(pixel_size))))))
    virt_w = max(16, int(round(virt_h * (phys_w / float(phys_h)))))
    return virt_w, virt_h


class AuroraRenderer:
    """Encapsulates all GLSL programs, textures, VAOs, and offscreen FBOs for one GL context."""

    def __init__(self, ctx: moderngl.Context) -> None:
        self.ctx = ctx

        fullscreen_vert = (SHADERS_DIR / "fullscreen.vert").read_text(encoding="utf-8")
        ribbon_vert = (SHADERS_DIR / "aurora_ribbon.vert").read_text(encoding="utf-8")
        ribbon_frag = (SHADERS_DIR / "aurora_ribbon.frag").read_text(encoding="utf-8")
        blur_frag = (SHADERS_DIR / "blur.frag").read_text(encoding="utf-8")
        sky_frag = (SHADERS_DIR / "sky_scene.frag").read_text(encoding="utf-8")
        water_frag = (SHADERS_DIR / "water_scene.frag").read_text(encoding="utf-8")
        present_frag = (SHADERS_DIR / "retro_present.frag").read_text(encoding="utf-8")

        self.prog_ribbon = ctx.program(vertex_shader=ribbon_vert, fragment_shader=ribbon_frag)
        self.prog_blur = ctx.program(vertex_shader=fullscreen_vert, fragment_shader=blur_frag)
        self.prog_sky = ctx.program(vertex_shader=fullscreen_vert, fragment_shader=sky_frag)
        self.prog_water = ctx.program(vertex_shader=fullscreen_vert, fragment_shader=water_frag)
        self.prog_present = ctx.program(vertex_shader=fullscreen_vert, fragment_shader=present_frag)

        # Empty VAOs driven by gl_VertexID / gl_InstanceID
        self.vao_ribbon = ctx.vertex_array(self.prog_ribbon, [])
        self.vao_blur = ctx.vertex_array(self.prog_blur, [])
        self.vao_sky = ctx.vertex_array(self.prog_sky, [])
        self.vao_water = ctx.vertex_array(self.prog_water, [])
        self.vao_present = ctx.vertex_array(self.prog_present, [])

        self.noise_tex = build_periodic_noise_texture(ctx, size=512)
        self.ascii_tex = build_ascii_stipple_atlas(ctx)
        self._targets: _RenderTargets | None = None

    def _create_fbo(self, w: int, h: int, linear: bool = True) -> tuple[moderngl.Texture, moderngl.Framebuffer]:
        tex = self.ctx.texture((max(4, w), max(4, h)), 4, dtype="f2")
        filt = (moderngl.LINEAR, moderngl.LINEAR) if linear else (moderngl.NEAREST, moderngl.NEAREST)
        tex.filter = filt
        tex.repeat_x = False
        tex.repeat_y = False
        fbo = self.ctx.framebuffer(color_attachments=[tex])
        return tex, fbo

    def _ensure_targets(self, phys_w: int, phys_h: int, virt_w: int, virt_h: int) -> _RenderTargets:
        if (
            self._targets is not None
            and self._targets.virt_w == virt_w
            and self._targets.virt_h == virt_h
            and self._targets.phys_w == phys_w
            and self._targets.phys_h == phys_h
        ):
            return self._targets

        if self._targets is not None:
            self._targets.release()

        tw = max(16, virt_w // 2)
        th = max(16, virt_h // 2)
        ww = max(12, virt_w // 6)
        wh = max(12, virt_h // 6)

        aurora_tex, aurora_fbo = self._create_fbo(virt_w, virt_h, linear=True)
        tight_a_tex, tight_a_fbo = self._create_fbo(tw, th, linear=True)
        tight_b_tex, tight_b_fbo = self._create_fbo(tw, th, linear=True)
        wide_a_tex, wide_a_fbo = self._create_fbo(ww, wh, linear=True)
        wide_b_tex, wide_b_fbo = self._create_fbo(ww, wh, linear=True)
        sky_tex, sky_fbo = self._create_fbo(virt_w, virt_h, linear=True)
        water_tex, water_fbo = self._create_fbo(virt_w, virt_h, linear=True)

        self._targets = _RenderTargets(
            phys_w=phys_w,
            phys_h=phys_h,
            virt_w=virt_w,
            virt_h=virt_h,
            aurora_tex=aurora_tex,
            aurora_fbo=aurora_fbo,
            tight_a_tex=tight_a_tex,
            tight_a_fbo=tight_a_fbo,
            tight_b_tex=tight_b_tex,
            tight_b_fbo=tight_b_fbo,
            wide_a_tex=wide_a_tex,
            wide_a_fbo=wide_a_fbo,
            wide_b_tex=wide_b_tex,
            wide_b_fbo=wide_b_fbo,
            sky_tex=sky_tex,
            sky_fbo=sky_fbo,
            water_tex=water_tex,
            water_fbo=water_fbo,
        )
        return self._targets

    def _run_blur(
        self,
        src_tex: moderngl.Texture,
        ping_fbo: moderngl.Framebuffer,
        ping_tex: moderngl.Texture,
        pong_fbo: moderngl.Framebuffer,
        iterations: int = 1,
    ) -> None:
        w, h = ping_fbo.size
        src = src_tex
        for _ in range(iterations):
            ping_fbo.use()
            self.ctx.viewport = (0, 0, w, h)
            src.use(location=0)
            _set_uniform(self.prog_blur, "u_source_tex", 0)
            _set_uniform(self.prog_blur, "u_texel_step", (1.0 / float(w), 0.0))
            self.vao_blur.render(moderngl.TRIANGLES, vertices=3)

            pong_fbo.use()
            self.ctx.viewport = (0, 0, w, h)
            ping_tex.use(location=0)
            _set_uniform(self.prog_blur, "u_source_tex", 0)
            _set_uniform(self.prog_blur, "u_texel_step", (0.0, 1.0 / float(h)))
            self.vao_blur.render(moderngl.TRIANGLES, vertices=3)
            src = pong_fbo.color_attachments[0]

    def render(
        self,
        target_fbo: moderngl.Framebuffer,
        phys_w: int,
        phys_h: int,
        settings: AppSettings,
        sim: SceneSimulation,
        audio: AudioMetrics,
        span_slice: tuple[float, float] = (0.0, 1.0),
    ) -> None:
        """Render the complete multi-pass frame into target_fbo."""
        phys_w = max(16, int(phys_w))
        phys_h = max(16, int(phys_h))
        virt_w, virt_h = _compute_virtual_size(
            phys_w, phys_h, settings.visual.retro_style, settings.visual.pixel_size
        )
        t = self._ensure_targets(phys_w, phys_h, virt_w, virt_h)

        c = settings.colors
        a = settings.animation
        v = settings.visual
        m = settings.mouse

        aspect = (phys_w / float(phys_h)) / max(span_slice[1], 1e-4)

        # ---- Pass 1: Instanced aurora curtains (additive HDR RGBA16F) ----
        t.aurora_fbo.use()
        self.ctx.viewport = (0, 0, virt_w, virt_h)
        self.ctx.clear(0.0, 0.0, 0.0, 0.0)
        self.ctx.disable(moderngl.DEPTH_TEST | moderngl.CULL_FACE)
        self.ctx.enable(moderngl.BLEND)
        self.ctx.blend_func = moderngl.ONE, moderngl.ONE

        self.noise_tex.use(location=0)
        _set_uniform(self.prog_ribbon, "u_noise_tex", 0)
        _set_uniform(self.prog_ribbon, "u_virtual_res", (float(virt_w), float(virt_h)))
        _set_uniform(self.prog_ribbon, "u_span_slice", span_slice)
        _set_uniform(self.prog_ribbon, "u_horizon", float(v.horizon_ratio))
        _set_uniform(self.prog_ribbon, "u_sim_time", float(sim.sim_time))
        _set_uniform(self.prog_ribbon, "u_flow_phase", float(sim.flow_phase))
        _set_uniform(self.prog_ribbon, "u_ray_phase", float(sim.ray_phase))
        _set_uniform(self.prog_ribbon, "u_activity", float(sim.activity))
        _set_uniform(self.prog_ribbon, "u_curtain_height", float(a.curtain_height))
        _set_uniform(self.prog_ribbon, "u_curtain_folds", float(a.curtain_folds))
        _set_uniform(self.prog_ribbon, "u_intensity", float(a.aurora_intensity))
        _set_uniform(self.prog_ribbon, "u_ray_sharpness", float(a.ray_sharpness))
        _set_uniform(self.prog_ribbon, "u_color_shift", float(a.color_shift))

        _set_uniform(self.prog_ribbon, "u_bass", float(audio.bass))
        _set_uniform(self.prog_ribbon, "u_mids", float(audio.mids))
        _set_uniform(self.prog_ribbon, "u_treble", float(audio.treble))
        _set_uniform(self.prog_ribbon, "u_beat", float(audio.beat))
        _set_uniform(self.prog_ribbon, "u_presence", float(audio.presence))

        _set_uniform(self.prog_ribbon, "u_col_hem", hex_to_rgb_float(c.aurora_hem))
        _set_uniform(self.prog_ribbon, "u_col_hem_alt", hex_to_rgb_float(c.aurora_hem_alt))
        _set_uniform(self.prog_ribbon, "u_col_body", hex_to_rgb_float(c.aurora_body))
        _set_uniform(self.prog_ribbon, "u_col_violet", hex_to_rgb_float(c.aurora_violet))
        _set_uniform(self.prog_ribbon, "u_col_crimson", hex_to_rgb_float(c.aurora_crimson))
        _set_uniform(self.prog_ribbon, "u_col_surge_white", hex_to_rgb_float(c.aurora_surge_white))
        _set_uniform(self.prog_ribbon, "u_col_surge_pink", hex_to_rgb_float(c.aurora_surge_pink))
        _set_uniform(self.prog_ribbon, "u_col_surge_blue", hex_to_rgb_float(c.aurora_surge_blue))

        surge_geom = [(0.0, 0.0, 0.1, 0.0)] * MAX_SURGES
        surge_col = [(0.0, 0.0, 0.0, 0.0)] * MAX_SURGES
        for idx, s in enumerate(sim.surges[:MAX_SURGES]):
            surge_geom[idx] = (float(s.curtain_idx), float(s.u_center), float(s.width), float(s.envelope))
            surge_col[idx] = (float(s.pink_w), float(s.blue_w), float(s.white_w), float(s.crimson_w))
        _set_uniform(self.prog_ribbon, "u_surge_geom", surge_geom)
        _set_uniform(self.prog_ribbon, "u_surge_color", surge_col)
        _set_uniform(self.prog_ribbon, "u_surge_count", min(len(sim.surges), MAX_SURGES))

        disturb_strength = m.aurora_disturbance_strength if (m.enabled and m.aurora_disturbance) else 0.0
        _set_uniform(
            self.prog_ribbon,
            "u_mouse",
            (float(sim.mouse_x), float(sim.mouse_y), float(sim.mouse_active), float(disturb_strength)),
        )
        _set_uniform(self.prog_ribbon, "u_mouse_vel", (float(sim.mouse_vx), float(sim.mouse_vy)))

        self.vao_ribbon.render(
            moderngl.TRIANGLES,
            vertices=6,
            instances=STRIPS_PER_CURTAIN * NUM_CURTAINS,
        )

        # ---- Pass 2: Dual-scale separable Gaussian bloom ----
        self.ctx.disable(moderngl.BLEND)
        self._run_blur(t.aurora_tex, t.tight_a_fbo, t.tight_a_tex, t.tight_b_fbo, iterations=2)
        self._run_blur(t.tight_b_tex, t.wide_a_fbo, t.wide_a_tex, t.wide_b_fbo, iterations=2)

        # ---- Pass 3: Sky, stars, shooting stars, aurora composite, & Nordic silhouette ----
        t.sky_fbo.use()
        self.ctx.viewport = (0, 0, virt_w, virt_h)
        t.aurora_tex.use(location=0)
        t.tight_b_tex.use(location=1)
        t.wide_b_tex.use(location=2)
        self.noise_tex.use(location=3)

        _set_uniform(self.prog_sky, "u_aurora_tex", 0)
        _set_uniform(self.prog_sky, "u_glow_tight_tex", 1)
        _set_uniform(self.prog_sky, "u_glow_wide_tex", 2)
        _set_uniform(self.prog_sky, "u_noise_tex", 3)
        _set_uniform(self.prog_sky, "u_virtual_res", (float(virt_w), float(virt_h)))
        _set_uniform(self.prog_sky, "u_span_slice", span_slice)
        _set_uniform(self.prog_sky, "u_aspect", float(aspect))
        _set_uniform(self.prog_sky, "u_horizon", float(v.horizon_ratio))
        _set_uniform(self.prog_sky, "u_sim_time", float(sim.sim_time))
        _set_uniform(self.prog_sky, "u_glow", float(a.glow))
        _set_uniform(self.prog_sky, "u_star_density", float(v.star_density))
        _set_uniform(self.prog_sky, "u_star_twinkle", float(v.star_twinkle))
        _set_uniform(self.prog_sky, "u_treble", float(audio.treble))
        _set_uniform(self.prog_sky, "u_presence", float(audio.presence))

        _set_uniform(self.prog_sky, "u_ambient_scatter", sim.ambient_scatter)
        _set_uniform(self.prog_sky, "u_sky_zenith", hex_to_rgb_float(c.sky_zenith))
        _set_uniform(self.prog_sky, "u_sky_horizon", hex_to_rgb_float(c.sky_horizon))
        _set_uniform(self.prog_sky, "u_sky_mist", hex_to_rgb_float(c.sky_mist))
        _set_uniform(self.prog_sky, "u_star_primary", hex_to_rgb_float(c.star_primary))
        _set_uniform(self.prog_sky, "u_star_secondary", hex_to_rgb_float(c.star_secondary))
        _set_uniform(self.prog_sky, "u_shooting_star_col", hex_to_rgb_float(c.shooting_star))
        _set_uniform(self.prog_sky, "u_landscape_near", hex_to_rgb_float(c.landscape_near))
        _set_uniform(self.prog_sky, "u_landscape_far", hex_to_rgb_float(c.landscape_far))
        _set_uniform(self.prog_sky, "u_shoreline_col", hex_to_rgb_float(c.shoreline))

        _set_uniform(self.prog_sky, "u_village_enabled", 1.0 if v.village_enabled else 0.0)
        _set_uniform(self.prog_sky, "u_village_density", float(v.village_density))
        _set_uniform(self.prog_sky, "u_village_window_lights", float(v.village_window_lights))

        star_pd = [(0.0, 0.0, 1.0, 0.0)] * MAX_SHOOTING_STARS
        star_mt = [(0.0, 0.0, 0.0, 0.0)] * MAX_SHOOTING_STARS
        for idx, st in enumerate(sim.shooting_stars[:MAX_SHOOTING_STARS]):
            star_pd[idx] = (float(st.start_x), float(st.start_y), float(st.dir_x), float(st.dir_y))
            star_mt[idx] = (float(st.length), float(st.progress), float(st.brightness), 1.0)
        _set_uniform(self.prog_sky, "u_star_pos_dir", star_pd)
        _set_uniform(self.prog_sky, "u_star_meta", star_mt)
        _set_uniform(self.prog_sky, "u_shooting_star_count", min(len(sim.shooting_stars), MAX_SHOOTING_STARS))

        self.vao_sky.render(moderngl.TRIANGLES, vertices=3)

        # ---- Pass 4: Reflective Arctic water & ripples ----
        t.water_fbo.use()
        self.ctx.viewport = (0, 0, virt_w, virt_h)
        t.sky_tex.use(location=0)
        self.noise_tex.use(location=1)

        _set_uniform(self.prog_water, "u_sky_scene_tex", 0)
        _set_uniform(self.prog_water, "u_noise_tex", 1)
        _set_uniform(self.prog_water, "u_virtual_res", (float(virt_w), float(virt_h)))
        _set_uniform(self.prog_water, "u_span_slice", span_slice)
        _set_uniform(self.prog_water, "u_aspect", float(aspect))
        _set_uniform(self.prog_water, "u_horizon", float(v.horizon_ratio))
        _set_uniform(self.prog_water, "u_sim_time", float(sim.sim_time))
        _set_uniform(self.prog_water, "u_water_reflection", float(v.water_reflection))
        _set_uniform(self.prog_water, "u_ripple_intensity", float(v.water_ripple_intensity))
        _set_uniform(self.prog_water, "u_ripple_speed", float(v.water_ripple_speed))
        _set_uniform(self.prog_water, "u_water_glints", float(v.water_glints))
        _set_uniform(self.prog_water, "u_water_striation", float(v.water_striation))
        _set_uniform(self.prog_water, "u_snowfall", float(v.snowfall))
        _set_uniform(self.prog_water, "u_bass", float(audio.bass))
        _set_uniform(self.prog_water, "u_treble", float(audio.treble))
        _set_uniform(self.prog_water, "u_presence", float(audio.presence))
        _set_uniform(self.prog_water, "u_water_deep", hex_to_rgb_float(c.water_deep))
        _set_uniform(self.prog_water, "u_water_shallow", hex_to_rgb_float(c.water_shallow))
        _set_uniform(self.prog_water, "u_water_highlight", hex_to_rgb_float(c.water_highlight))
        _set_uniform(self.prog_water, "u_ambient_scatter", sim.ambient_scatter)

        ripple_arr = [(0.0, 0.0, 0.0, 0.0)] * MAX_RIPPLES
        if m.enabled and m.water_ripples:
            for idx, rp in enumerate(sim.ripples[:MAX_RIPPLES]):
                ripple_arr[idx] = (float(rp.x), float(rp.y), float(rp.age), float(rp.strength))
            ripple_count = min(len(sim.ripples), MAX_RIPPLES)
        else:
            ripple_count = 0
        _set_uniform(self.prog_water, "u_ripples", ripple_arr)
        _set_uniform(self.prog_water, "u_ripple_count", ripple_count)

        self.vao_water.render(moderngl.TRIANGLES, vertices=3)

        # ---- Pass 5: Retro quantization / dithering / filmic present ----
        retro_mode = _RETRO_MODE_MAP.get(v.retro_style, 0)
        if retro_mode in (0, 1):
            t.water_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        else:
            t.water_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)

        target_fbo.use()
        self.ctx.viewport = (0, 0, phys_w, phys_h)
        t.water_tex.use(location=0)
        self.ascii_tex.use(location=1)

        _set_uniform(self.prog_present, "u_scene_tex", 0)
        _set_uniform(self.prog_present, "u_ascii_atlas", 1)
        _set_uniform(self.prog_present, "u_phys_res", (float(phys_w), float(phys_h)))
        _set_uniform(self.prog_present, "u_virtual_res", (float(virt_w), float(virt_h)))
        _set_uniform(self.prog_present, "u_retro_mode", retro_mode)
        _set_uniform(self.prog_present, "u_brightness", float(a.brightness))
        _set_uniform(self.prog_present, "u_dither_strength", float(v.dither_strength))
        _set_uniform(self.prog_present, "u_vignette", float(v.vignette))

        self.vao_present.render(moderngl.TRIANGLES, vertices=3)

    def release(self) -> None:
        if self._targets is not None:
            self._targets.release()
            self._targets = None
        for obj in (
            self.noise_tex,
            self.ascii_tex,
            self.vao_ribbon,
            self.vao_blur,
            self.vao_sky,
            self.vao_water,
            self.vao_present,
            self.prog_ribbon,
            self.prog_blur,
            self.prog_sky,
            self.prog_water,
            self.prog_present,
        ):
            try:
                obj.release()
            except Exception:
                pass
