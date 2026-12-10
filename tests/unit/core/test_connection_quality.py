import httpx
import pytest

from fultos.core.connection_quality import grade, measure


@pytest.mark.parametrize(("milliseconds", "label"), [
    (100, "Ultrafast"), (101, "Fast"), (251, "Good"), (501, "Medium"), (1001, "Poor"),
])
def test_quality_thresholds(milliseconds: int, label: str) -> None:
    assert grade(milliseconds) == label


async def test_connection_measurement_sends_no_credentials() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.method == "HEAD"
        assert request.url.path == "/v1/models"
        assert "Authorization" not in request.headers
        return httpx.Response(401)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        label, elapsed = await measure(client, "https://models.invalid/v1")
        assert label != "Poor"
        assert isinstance(elapsed, int)
        assert await measure(client, "") == ("—", None)


async def test_unreachable_endpoint_is_poor() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unavailable", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        assert await measure(client, "https://models.invalid/v1") == ("Poor", None)
