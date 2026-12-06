"""Unit tests for SceneSimulation surges, shooting stars, mouse ripples, and determinism."""

from __future__ import annotations

from aurora_eves.audio.analyzer import preset_metrics
from aurora_eves.config.settings import AppSettings
from aurora_eves.render.simulation import MAX_RIPPLES, MAX_SHOOTING_STARS, MAX_SURGES, SceneSimulation


def test_simulation_caps_and_lifecycles() -> None:
    cfg = AppSettings()
    sim = SceneSimulation(seed=42)
    silent = preset_metrics("silent")

    for _ in range(MAX_SURGES + 4):
        sim.trigger_surge()
    assert len(sim.surges) == MAX_SURGES

    for _ in range(MAX_SHOOTING_STARS + 3):
        sim.trigger_shooting_star()
    assert len(sim.shooting_stars) == MAX_SHOOTING_STARS

    for i in range(MAX_RIPPLES + 5):
        sim.add_water_ripple(0.1 + 0.02 * i, 0.2)
    assert len(sim.ripples) == MAX_RIPPLES

    # Advance enough time for all active transient elements to expire cleanly
    for _ in range(400):
        sim.step(0.05, cfg, silent)
    assert len(sim.ripples) == 0


def test_beat_triggers_surge_and_seek_determinism() -> None:
    cfg = AppSettings()
    beat = preset_metrics("beat")

    sim1 = SceneSimulation(seed=1805)
    sim1.seek_to(8.0, cfg, beat)

    sim2 = SceneSimulation(seed=1805)
    sim2.seek_to(8.0, cfg, beat)

    assert sim1.sim_time == sim2.sim_time
    assert sim1.activity == sim2.activity
    assert len(sim1.surges) == len(sim2.surges)
    assert sim1.ambient_scatter == sim2.ambient_scatter
    assert len(sim1.surges) >= 1
