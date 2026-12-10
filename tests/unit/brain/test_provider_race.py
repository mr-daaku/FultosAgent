import asyncio
from unittest.mock import AsyncMock

from fultos.brain.provider_race import first_valid
from fultos.core.config import ModelEntry
from fultos.integrations.fast_options import neutral_reasoning


async def test_primary_only_when_it_finishes_by_hedge_deadline() -> None:
    primary = AsyncMock(return_value="primary")
    backup = AsyncMock(return_value="backup")
    assert await first_valid(primary, backup, .05) == "primary"
    backup.assert_not_called()


async def test_slow_primary_is_cancelled_when_backup_returns() -> None:
    stopped = asyncio.Event()

    async def primary() -> None:
        try:
            await asyncio.sleep(5)
        finally:
            stopped.set()

    assert await first_valid(primary, AsyncMock(return_value="backup"), .01) == "backup"
    assert stopped.is_set()


async def test_invalid_primary_dispatches_backup_without_delay() -> None:
    async with asyncio.timeout(.3):
        result = await first_valid(AsyncMock(return_value=None), AsyncMock(return_value=1), 3)
    assert result == 1


def test_reasoning_switch_is_scoped_to_compatible_endpoint() -> None:
    entry = ModelEntry(name="sample", task="fast", model_id="nemotron-reasoning",
                       base_url="https://integrate.api.nvidia.com/v1", api_key_env="MODEL_KEY")
    assert neutral_reasoning(entry) == {"chat_template_kwargs": {"enable_thinking": False}}
    assert not neutral_reasoning(entry.model_copy(update={"base_url": "https://offline.invalid"}))
