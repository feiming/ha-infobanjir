import pytest

@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def _clock(freezer):
    freezer.move_to("2026-12-20 05:40:00+00:00")  # 13:40 in Malaysia
