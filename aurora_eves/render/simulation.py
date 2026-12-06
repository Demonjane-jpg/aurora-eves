"""Shared scene simulation: aurora surges, shooting stars, mouse ripples, and ambient scatter."""

from __future__ import annotations

from dataclasses import dataclass
import math
import random

from aurora_eves.audio.analyzer import AudioMetrics
from aurora_eves.config.settings import AppSettings, hex_to_rgb_float

MAX_SURGES = 8
MAX_SHOOTING_STARS = 4
MAX_RIPPLES = 16
NUM_CURTAINS = 5


@dataclass
class SurgePacket:
    """Traveling luminous surge wave sweeping across an aurora curtain."""

    curtain_idx: int
    u_center: float
    width: float
    speed: float
    age: float
    life: float
    intensity: float
    pink_w: float
    blue_w: float
    white_w: float
    crimson_w: float

    @property
    def envelope(self) -> float:
        if self.life <= 0.0:
            return 0.0
        p = self.age / self.life
        if p <= 0.0 or p >= 1.0:
            return 0.0
        rise = min(1.0, p / 0.16)
        fall = min(1.0, (1.0 - p) / 0.34)
        s_rise = rise * rise * (3.0 - 2.0 * rise)
        s_fall = fall * fall * (3.0 - 2.0 * fall)
        return s_rise * s_fall * self.intensity


@dataclass
class ShootingStar:
    """Diagonal meteor streak rendered in sky and naturally reflected in water."""

    start_x: float
    start_y: float
    dir_x: float
    dir_y: float
    length: float
    age: float
    life: float
    brightness: float

    @property
    def progress(self) -> float:
        return max(0.0, min(1.0, self.age / max(self.life, 1e-4)))


@dataclass
class WaterRipple:
    """Interactive circular damped water ripple spawned by mouse movement/clicks."""

    x: float
    y: float
    age: float
    max_age: float
    strength: float


class SceneSimulation:
    """Maintains all temporal animation state shared across monitors."""

    def __init__(self, seed: int = 1805) -> None:
        self._seed = seed
        self._rng = random.Random(seed)
        self.sim_time: float = 0.0
        self.wall_time: float = 0.0
        self.activity: float = 0.55

        self.surges: list[SurgePacket] = []
        self.shooting_stars: list[ShootingStar] = []
        self.ripples: list[WaterRipple] = []

        self._surge_timer: float = 2.4
        self._star_timer: float = 4.5
        self._beat_surge_cooldown: float = 0.0
        self._treble_star_cooldown: float = 0.0

        # Mouse state in normalized screen coordinates [0..1] (OpenGL bottom-up y)
        self.mouse_x: float = 0.5
        self.mouse_y: float = 0.5
        self.mouse_vx: float = 0.0
        self.mouse_vy: float = 0.0
        self.mouse_active: float = 0.0
        self._last_ripple_x: float = -10.0
        self._last_ripple_y: float = -10.0
        self._ripple_spawn_cooldown: float = 0.0

        # Smoothly integrated audio-driven phases
        self.flow_phase: float = 0.0
        self.ray_phase: float = 0.0
        self.ambient_scatter: tuple[float, float, float, float] = (0.06, 0.28, 0.34, 0.45)

    def reset(self) -> None:
        self._rng = random.Random(self._seed)
        self.sim_time = 0.0
        self.wall_time = 0.0
        self.activity = 0.55
        self.surges.clear()
        self.shooting_stars.clear()
        self.ripples.clear()
        self._surge_timer = 2.4
        self._star_timer = 4.5
        self._beat_surge_cooldown = 0.0
        self._treble_star_cooldown = 0.0
        self.flow_phase = 0.0
        self.ray_phase = 0.0

    def trigger_surge(
        self,
        curtain_idx: int | None = None,
        intensity: float = 1.0,
        white_bias: float = 0.35,
        crimson_bias: float = 0.6,
    ) -> None:
        """Spawn a luminous traveling surge wave along one of the aurora curtains."""
        if len(self.surges) >= MAX_SURGES:
            # Replace oldest faintest surge
            self.surges.pop(0)
        idx = curtain_idx if curtain_idx is not None else self._rng.randint(0, NUM_CURTAINS - 1)
        direction = 1.0 if self._rng.random() < 0.52 else -1.0
        u_start = self._rng.uniform(0.18, 0.45) if direction > 0 else self._rng.uniform(0.55, 0.82)
        speed = direction * self._rng.uniform(0.055, 0.12)
        width = self._rng.uniform(0.14, 0.26)
        life = self._rng.uniform(3.2, 6.4)
        pink_w = self._rng.uniform(0.15, 0.65)
        blue_w = self._rng.uniform(0.10, 0.50)
        white_w = max(0.0, min(1.0, white_bias + self._rng.uniform(-0.15, 0.35)))
        crimson_w = max(0.0, min(1.0, crimson_bias + self._rng.uniform(-0.2, 0.35)))
        self.surges.append(
            SurgePacket(
                curtain_idx=idx,
                u_center=u_start,
                width=width,
                speed=speed,
                age=0.0,
                life=life,
                intensity=max(0.2, min(1.6, intensity)),
                pink_w=pink_w,
                blue_w=blue_w,
                white_w=white_w,
                crimson_w=crimson_w,
            )
        )

    def trigger_shooting_star(self, brightness: float = 1.0) -> None:
        """Spawn a diagonal shooting star across the upper sky."""
        if len(self.shooting_stars) >= MAX_SHOOTING_STARS:
            self.shooting_stars.pop(0)
        # Keep stars clearly above the treeline (y in [0.64..0.95] OpenGL bottom-up)
        go_right = self._rng.random() < 0.55
        start_x = self._rng.uniform(0.12, 0.62) if go_right else self._rng.uniform(0.38, 0.88)
        start_y = self._rng.uniform(0.72, 0.96)
        angle = self._rng.uniform(-0.62, -0.28) if go_right else math.pi + self._rng.uniform(0.28, 0.62)
        dir_x = math.cos(angle)
        dir_y = math.sin(angle)
        length = self._rng.uniform(0.14, 0.26)
        life = self._rng.uniform(0.75, 1.25)
        self.shooting_stars.append(
            ShootingStar(
                start_x=start_x,
                start_y=start_y,
                dir_x=dir_x,
                dir_y=dir_y,
                length=length,
                age=0.0,
                life=life,
                brightness=max(0.4, min(1.5, brightness)),
            )
        )

    def add_water_ripple(self, norm_x: float, norm_y: float, strength: float = 1.0) -> None:
        """Spawn an expanding circular water ripple at normalized OpenGL coordinates."""
        if len(self.ripples) >= MAX_RIPPLES:
            self.ripples.pop(0)
        self.ripples.append(
            WaterRipple(
                x=max(0.0, min(1.0, norm_x)),
                y=max(0.0, min(1.0, norm_y)),
                age=0.0,
                max_age=2.6,
                strength=max(0.1, min(2.5, strength)),
            )
        )

    def update_mouse(
        self,
        norm_x: float,
        norm_y_gl: float,
        pressed: bool,
        active: bool,
        settings: AppSettings,
        dt: float,
    ) -> None:
        """Update smooth mouse disturbance and spawn water ripples when pointer is over the lake."""
        if not settings.mouse.enabled or not active:
            decay = math.exp(-dt / 0.5)
            self.mouse_active *= decay
            self.mouse_vx *= decay
            self.mouse_vy *= decay
            return

        nx = max(0.0, min(1.0, norm_x))
        ny = max(0.0, min(1.0, norm_y_gl))
        inv_dt = 1.0 / max(dt, 1e-3)
        inst_vx = max(-3.0, min(3.0, (nx - self.mouse_x) * inv_dt))
        inst_vy = max(-3.0, min(3.0, (ny - self.mouse_y) * inv_dt))

        alpha = 1.0 - math.exp(-dt / 0.06)
        self.mouse_x += (nx - self.mouse_x) * alpha
        self.mouse_y += (ny - self.mouse_y) * alpha
        self.mouse_vx += (inst_vx - self.mouse_vx) * alpha
        self.mouse_vy += (inst_vy - self.mouse_vy) * alpha
        self.mouse_active = min(1.0, self.mouse_active + (1.0 - self.mouse_active) * 0.35)

        if settings.mouse.water_ripples and ny < settings.visual.horizon_ratio:
            dist = math.hypot(nx - self._last_ripple_x, ny - self._last_ripple_y)
            speed_mag = math.hypot(inst_vx, inst_vy)
            if pressed and self._ripple_spawn_cooldown <= 0.0:
                self.add_water_ripple(nx, ny, strength=1.35 * settings.mouse.water_ripple_strength)
                self._last_ripple_x, self._last_ripple_y = nx, ny
                self._ripple_spawn_cooldown = 0.14
            elif dist > 0.025 and speed_mag > 0.08 and self._ripple_spawn_cooldown <= 0.0:
                self.add_water_ripple(nx, ny, strength=0.75 * settings.mouse.water_ripple_strength)
                self._last_ripple_x, self._last_ripple_y = nx, ny
                self._ripple_spawn_cooldown = 0.12

    def step(self, dt: float, settings: AppSettings, audio: AudioMetrics) -> None:
        """Advance simulation state by dt seconds."""
        dt = max(0.0, min(0.1, float(dt)))
        speed = settings.animation.speed
        eff_dt = dt * speed

        self.wall_time += dt
        self.sim_time += eff_dt
        self._ripple_spawn_cooldown = max(0.0, self._ripple_spawn_cooldown - dt)
        self._beat_surge_cooldown = max(0.0, self._beat_surge_cooldown - dt)
        self._treble_star_cooldown = max(0.0, self._treble_star_cooldown - dt)

        # Organic storm activity curve (smooth arcs alternating with luminous curtain swells)
        t = self.sim_time
        ambient_act = (
            0.52
            + 0.24 * math.sin(t * 0.21 + 0.4)
            + 0.16 * math.sin(t * 0.47 - 0.8)
            + 0.08 * math.cos(t * 0.11)
        )
        ambient_act = max(0.22, min(1.0, ambient_act))

        audio_act = min(1.25, 0.30 + 0.72 * audio.energy + 0.28 * audio.beat)
        target_act = ambient_act * (1.0 - audio.presence) + audio_act * audio.presence
        act_alpha = 1.0 - math.exp(-dt / 0.28)
        self.activity += (target_act - self.activity) * act_alpha

        # Continuous phase accumulation prevents speed/audio jumps from snapping curtains backward
        self.flow_phase += eff_dt * (0.28 + 0.34 * audio.mids * audio.presence)
        self.ray_phase += eff_dt * (0.55 + 0.75 * audio.treble * audio.presence)

        # Advance & prune surges
        for surge in self.surges:
            surge.age += eff_dt * (1.0 + 0.45 * audio.energy * audio.presence)
            surge.u_center = (surge.u_center + surge.speed * eff_dt) % 1.0
        self.surges = [s for s in self.surges if s.age < s.life]

        # Ambient surge spawning
        surge_rate = max(0.0, settings.animation.ambient_surge_rate)
        if surge_rate > 0.01:
            self._surge_timer -= eff_dt * surge_rate
            if self._surge_timer <= 0.0:
                self.trigger_surge(
                    intensity=self._rng.uniform(0.65, 1.15),
                    white_bias=self._rng.uniform(0.15, 0.55),
                    crimson_bias=self._rng.uniform(0.35, 0.85),
                )
                self._surge_timer = self._rng.uniform(2.2, 4.8)

        # Beat-driven surge waves
        if audio.beat_triggered and self._beat_surge_cooldown <= 0.0:
            self.trigger_surge(
                intensity=0.85 + 0.55 * audio.beat,
                white_bias=0.35 + 0.45 * audio.bass,
                crimson_bias=0.45 + 0.50 * audio.treble,
            )
            self._beat_surge_cooldown = 0.55

        # Advance & prune shooting stars
        for star in self.shooting_stars:
            star.age += dt
        self.shooting_stars = [s for s in self.shooting_stars if s.age < s.life]

        star_freq = settings.visual.shooting_star_frequency
        if star_freq > 0.01:
            self._star_timer -= dt * star_freq
            if self._star_timer <= 0.0:
                self.trigger_shooting_star(brightness=self._rng.uniform(0.85, 1.25))
                self._star_timer = self._rng.uniform(5.0, 10.5)
        if (
            star_freq > 0.2
            and audio.beat_triggered
            and audio.treble > 0.65
            and self._treble_star_cooldown <= 0.0
            and len(self.shooting_stars) == 0
        ):
            self.trigger_shooting_star(brightness=1.15)
            self._treble_star_cooldown = 6.0

        # Advance & prune water ripples
        for ripple in self.ripples:
            ripple.age += dt
        self.ripples = [r for r in self.ripples if r.age < r.max_age]

        # Analytical CPU ambient aurora scatter estimate (avoids GPU readback stalls)
        hem = hex_to_rgb_float(settings.colors.aurora_hem)
        body = hex_to_rgb_float(settings.colors.aurora_body)
        violet = hex_to_rgb_float(settings.colors.aurora_violet)
        crimson = hex_to_rgb_float(settings.colors.aurora_crimson)
        white = hex_to_rgb_float(settings.colors.aurora_surge_white)

        surge_sum = sum(s.envelope for s in self.surges)
        crimson_mix = min(0.55, 0.12 + 0.22 * surge_sum + 0.25 * audio.treble * audio.presence)
        white_mix = min(0.35, 0.08 * surge_sum + 0.16 * audio.beat * audio.presence)

        base_r = 0.50 * hem[0] + 0.35 * body[0] + 0.15 * violet[0]
        base_g = 0.50 * hem[1] + 0.35 * body[1] + 0.15 * violet[1]
        base_b = 0.50 * hem[2] + 0.35 * body[2] + 0.15 * violet[2]

        sr = base_r * (1.0 - crimson_mix) + crimson[0] * crimson_mix + white[0] * white_mix
        sg = base_g * (1.0 - crimson_mix) + crimson[1] * crimson_mix + white[1] * white_mix
        sb = base_b * (1.0 - crimson_mix) + crimson[2] * crimson_mix + white[2] * white_mix
        energy = min(
            1.4,
            (0.35 + 0.45 * self.activity + 0.18 * surge_sum + 0.35 * audio.energy * audio.presence)
            * settings.animation.aurora_intensity,
        )
        self.ambient_scatter = (sr, sg, sb, energy)

    def seek_to(self, target_seconds: float, settings: AppSettings, audio: AudioMetrics) -> None:
        """Deterministically step simulation from t=0 to target_seconds (for headless renders/tests)."""
        self.reset()
        dt = 1.0 / 30.0
        steps = max(0, int(round(max(0.0, target_seconds) / dt)))
        # Seed one initial graceful surge and schedule a visible shooting star around t=7s & t=17s
        for idx in range(steps):
            t_cur = idx * dt
            if idx == 15:
                self.trigger_surge(curtain_idx=1, intensity=0.9, white_bias=0.2, crimson_bias=0.3)
            if abs(t_cur - 7.8) < dt * 0.6:
                self.trigger_surge(curtain_idx=2, intensity=1.15, white_bias=0.35, crimson_bias=0.95)
            if abs(t_cur - 12.6) < dt * 0.6:
                self.trigger_surge(curtain_idx=0, intensity=1.4, white_bias=0.95, crimson_bias=0.85)
                self.trigger_surge(curtain_idx=2, intensity=1.2, white_bias=0.8, crimson_bias=0.9)
            if abs(t_cur - 6.6) < dt * 0.6 or abs(t_cur - 16.6) < dt * 0.6:
                if settings.visual.shooting_star_frequency > 0.0:
                    self.trigger_shooting_star(brightness=1.15)
            self.step(dt, settings, audio)
