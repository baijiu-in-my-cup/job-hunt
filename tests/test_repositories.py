import pathlib
from collections.abc import Iterator
from datetime import datetime

import pytest
from sqlalchemy import select

from job_hunt.database.models import JobModel, TraceModel
from job_hunt.database.repositories import Repositories
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import EvaluationItem, Trace

STARTED_AT = datetime(2026, 12, 10, 6, 0, 0)


@pytest.fixture
def database(tmp_path: pathlib.Path) -> Iterator[Database]:
    with Database(f"sqlite:///{tmp_path / 'jobs.db'}") as opened:
        yield opened


def trace(domain: str) -> Trace:
    return Trace(domain=domain, started_at=STARTED_AT)


def stored_domains(database: Database) -> list[str]:
    with database.session() as db_session:
        return [row.domain for row in db_session.scalars(select(TraceModel)).all()]


def interested_of(database: Database) -> bool | None:
    with database.session() as db_session:
        row = db_session.get(JobModel, ("boss", "job-1"))
    assert row is not None
    return row.interested


def test_commits_whole_batch_on_exit(database: Database) -> None:
    with database.session() as db_session:
        repositories = Repositories(db_session)
        repositories.traces.save(trace("a"))
        repositories.traces.save(trace("b"))

    assert stored_domains(database) == ["a", "b"]


def test_rolls_back_all_tables_on_error(database: Database) -> None:
    with database.session() as db_session:
        db_session.add(
            JobModel(
                platform="boss",
                job_id="job-1",
                title="Python 后端工程师",
                first_seen_at=STARTED_AT.isoformat(),
                last_seen_at=STARTED_AT.isoformat(),
            )
        )

    with (
        pytest.raises(RuntimeError, match="写入中途失败"),
        database.session() as db_session,
    ):
        repositories = Repositories(db_session)
        repositories.jobs.apply_evaluations(
            [
                EvaluationItem(
                    platform="boss",
                    job_id="job-1",
                    interested=True,
                    greeting_message="您好，我对这个岗位很感兴趣",
                )
            ]
        )
        repositories.traces.save(trace("a"))
        raise RuntimeError("写入中途失败")

    assert stored_domains(database) == []
    assert interested_of(database) is None
