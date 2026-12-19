"""
Shared pytest fixtures (weather/sim session-scoped for performance;
project fresh per test).

* ``weather_609``: real weather DataFrame for Fengxian 2023 (disk-cached).
* ``project_609``: DesignProject from preset_609 (Fengxian lettuce PFAL).
* ``sim_609``: DesignEngine.run() result for the preset_609 project.
"""

import pytest

from vfed.design.project import DesignProject
from vfed.design.presets import preset_609
from vfed.design.engine import DesignEngine
from vfed.weather.weather_bridge import fetch_weather


@pytest.fixture(scope="session")
def weather_609():
    """Hourly weather for Fengxian 2023 — real API, disk-cached."""
    return fetch_weather(
        lat=30.9, lon=121.5, year=2023, tz_hours=8.0, tilt=20.0, azimuth=180.0,
        cache_dir="weather_cache", force=False,
    )


@pytest.fixture()
def project_609():
    """Fengxian lettuce PFAL (preset 609) DesignProject (fresh per test).

    Function-scoped on purpose: preset_609() is a cheap pure dataclass
    build, and a session-shared instance was mutated in place by earlier
    tests (control/profile overrides + engine.run() write-backs), which
    leaked state into later files.
    """
    return preset_609()


@pytest.fixture(scope="session")
def sim_609():
    """Single-point engine.run() result for preset_609.

    Builds its own preset (not project_609) to avoid a ScopeMismatch now
    that project_609 is function-scoped.
    """
    engine = DesignEngine(cache_dir="weather_cache")
    return engine.run(preset_609())
