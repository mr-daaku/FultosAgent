import pytest
from pydantic import ValidationError

from fultos.core.link_settings import LinkCfg


def test_link_starts_disabled_and_sensible() -> None:
    config = LinkCfg()
    assert (config.enabled, config.port, config.key_mode) == (False, 8766, "per_start")
    assert not config.allow_confirm_from_phone and not config.allow_remote_shutdown
    assert (config.screen.fps, config.screen.quality, config.screen.max_w) == (8, 55, 1280)


@pytest.mark.parametrize("data", [
    {"port": 65536}, {"bind": "not-an-ip"}, {"allow_confirm_from_phone": True},
    {"allow_remote_shutdown": True}, {"screen": {"fps": 25}},
])
def test_invalid_or_reserved_configuration_fails(data: dict) -> None:
    with pytest.raises(ValidationError):
        LinkCfg.model_validate(data)
