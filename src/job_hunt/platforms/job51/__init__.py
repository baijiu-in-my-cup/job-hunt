from collections.abc import AsyncIterator

from job_hunt.platforms import CollectOptions, PlatformPage
from job_hunt.schemas import JobPosting

from .collect import CollectJob51Options, CollectWorker

__all__ = ["CollectJob51Options", "Job51Page"]


class Job51Page(PlatformPage):
    async def collect(
        self, options: CollectOptions | None = None
    ) -> AsyncIterator[JobPosting]:
        options = options or CollectJob51Options()
        assert isinstance(options, CollectJob51Options), (
            "51job 采集必须用 CollectJob51Options"
        )
        async for job in CollectWorker(page=self.page, options=options).run():
            yield job
