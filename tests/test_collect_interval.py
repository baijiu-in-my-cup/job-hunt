import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from job_hunt.platforms.boss.collect import CollectOptions, CollectWorker
from job_hunt.schemas import TimeInterval


def _make_worker(next_page_interval: TimeInterval) -> CollectWorker:
    page = MagicMock()
    page.goto = AsyncMock()
    page.locator.return_value.last.scroll_into_view_if_needed = AsyncMock()
    return CollectWorker(page, CollectOptions(next_page_interval=next_page_interval))


def test_take_page_waits_on_every_page() -> None:
    # AI: 队列预填后 _take_page 不触发导航，等待仍要发生，否则连续页间隔失控
    worker = _make_worker(TimeInterval(min_seconds=0.01, max_seconds=0.02))
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def scenario() -> None:
        with (
            patch("job_hunt.platforms.boss.collect.asyncio.sleep", new=fake_sleep),
            patch.object(
                CollectWorker, "_take_response", new=AsyncMock(return_value=None)
            ),
        ):
            for page_index in (1, 2, 3):
                await worker._take_page(page_index)

    asyncio.run(scenario())
    assert len(sleeps) == 3
    assert all(0.01 <= value <= 0.02 for value in sleeps)


def test_next_page_interval_can_be_disabled() -> None:
    worker = _make_worker(TimeInterval(min_seconds=0.0, max_seconds=0.0))
    assert worker.options.next_page_interval.sample() == 0.0
