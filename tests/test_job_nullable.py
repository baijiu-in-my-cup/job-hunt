import pathlib
from collections.abc import Iterator
from datetime import datetime

import pytest

from job_hunt.database.models import JobModel
from job_hunt.database.repositories import Repositories
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import JobPosting, PlatformEnum

NOW = datetime(2026, 12, 11, 12, 0, 0)


@pytest.fixture
def database(tmp_path: pathlib.Path) -> Iterator[Database]:
    with Database(f"sqlite:///{tmp_path / 'jobs.db'}") as opened:
        yield opened


def test_none_fields_roundtrip_as_null(database: Database) -> None:
    job = JobPosting(
        platform=PlatformEnum.JOB51,
        job_id="job-null",
        title="岗位",
        job_url=None,
        company_url=None,
        description=None,
        first_seen_at=NOW,
        last_seen_at=NOW,
    )

    with database.session() as db_session:
        repositories = Repositories(db_session)
        assert repositories.jobs.upsert(job) == "new"

    with database.session() as db_session:
        row = db_session.get(JobModel, (PlatformEnum.JOB51, "job-null"))
        assert row is not None
        assert row.job_url is None
        assert row.company_url is None
        assert row.description is None
        restored = JobPosting.model_validate(row)
        assert restored.job_url is None
        assert restored.company_url is None
        assert restored.description is None
