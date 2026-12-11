import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from job_hunt.platforms.boss.collect import CollectBossOptions, CollectWorker
from job_hunt.schemas import TimeInterval


def _make_worker(next_page_interval: TimeInterval) -> CollectWorker:
    page = MagicMock()
    page.goto = AsyncMock()
    page.locator.return_value.last.scroll_into_view_if_needed = AsyncMock()
    return CollectWorker(
        page, CollectBossOptions(next_page_interval=next_page_interval)
    )


def _run_scenario(worker: CollectWorker, sleeps: list[float]) -> None:
    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    response = MagicMock()
    response.zp_data.job_list = []

    async def scenario() -> None:
        with (
            patch("job_hunt.platforms.boss.collect.asyncio.sleep", new=fake_sleep),
            patch.object(
                CollectWorker, "_take_page", new=AsyncMock(return_value=response)
            ),
        ):
            async for _ in worker.run():
                pass

    asyncio.run(scenario())


def test_run_waits_between_pages_only() -> None:
    # AI: 首屏导航前与末页取完都不等，间隔只落在两次取页之间
    worker = _make_worker(TimeInterval(min_seconds=0.01, max_seconds=0.02))
    worker.options.page_end = 3
    sleeps: list[float] = []
    _run_scenario(worker, sleeps)
    assert len(sleeps) == 2
    assert all(0.01 <= value <= 0.02 for value in sleeps)


def test_run_still_waits_before_skipped_pages() -> None:
    # AI: page_start 之前的页只滚动不采集，间隔照样要等，否则连续滚动零间隔
    worker = _make_worker(TimeInterval(min_seconds=0.01, max_seconds=0.02))
    worker.options.page_start = 2
    worker.options.page_end = 3
    sleeps: list[float] = []
    _run_scenario(worker, sleeps)
    assert len(sleeps) == 2


def test_next_page_interval_can_be_disabled() -> None:
    worker = _make_worker(TimeInterval(min_seconds=0.0, max_seconds=0.0))
    assert worker.options.next_page_interval.sample() == 0.0
