import pathlib
from collections.abc import Iterator
from datetime import datetime

import pytest

from job_hunt.database.models import ConversationModel, JobModel
from job_hunt.database.repositories import Repositories
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import EvaluationItem

GREETING = "您好，我对这个岗位很感兴趣"
CREATED_AT = datetime(2026, 12, 10, 6, 0, 0)


@pytest.fixture
def database(tmp_path: pathlib.Path) -> Iterator[Database]:
    with Database(f"sqlite:///{tmp_path / 'jobs.db'}") as opened:
        yield opened


def seed_job(database: Database, job_id: str = "job-1") -> None:
    with database.session() as session:
        session.add(
            JobModel(
                platform="boss",
                job_id=job_id,
                title="Python 后端工程师",
                company_name="某某科技",
                job_url=f"https://www.zhipin.com/job_detail/{job_id}.html",
                first_seen_at=CREATED_AT.isoformat(),
                last_seen_at=CREATED_AT.isoformat(),
            )
        )


def seed_conversation(database: Database, status: str = "pending") -> None:
    with database.session() as session:
        session.add(
            ConversationModel(
                platform="boss",
                job_id="job-1",
                status=status,
                initiator="ai",
                retry_count=0,
                pending_message=GREETING,
                error=None,
                messages=[],
                created_at=CREATED_AT.isoformat(),
                updated_at=CREATED_AT.isoformat(),
            )
        )


def interested_of(database: Database, job_id: str = "job-1") -> bool | None:
    with database.session() as session:
        row = session.get(JobModel, ("boss", job_id))
    assert row is not None
    return row.interested


def conversation_of(
    database: Database, job_id: str = "job-1"
) -> ConversationModel | None:
    with database.session() as session:
        return session.get(ConversationModel, ("boss", job_id))


def test_apply_evaluations_writes_both_verdicts(database: Database) -> None:
    seed_job(database, "job-1")
    seed_job(database, "job-2")

    with database.session() as db_session:
        repositories = Repositories(db_session)
        repositories.jobs.apply_evaluations(
            [
                EvaluationItem(
                    platform="boss",
                    job_id="job-1",
                    interested=True,
                    greeting_message=GREETING,
                ),
                EvaluationItem(platform="boss", job_id="job-2", interested=False),
            ]
        )

    assert interested_of(database, "job-1") is True
    assert interested_of(database, "job-2") is False


def test_apply_evaluations_rejects_missing_job(database: Database) -> None:
    seed_job(database)

    with (
        pytest.raises(ValueError, match="岗位不存在"),
        database.session() as db_session,
    ):
        Repositories(db_session).jobs.apply_evaluations(
            [
                EvaluationItem(
                    platform="boss",
                    job_id="job-1",
                    interested=True,
                    greeting_message=GREETING,
                ),
                EvaluationItem(
                    platform="boss",
                    job_id="job-missing",
                    interested=True,
                    greeting_message=GREETING,
                ),
            ]
        )

    # AI: 校验先于写入，缺一个就整批不落，避免只写半截
    assert interested_of(database, "job-1") is None


def test_sync_evaluations_creates_pending_conversation(database: Database) -> None:
    with database.session() as db_session:
        repositories = Repositories(db_session)
        created, discarded = repositories.conversations.sync_evaluations(
            [
                EvaluationItem(
                    platform="boss",
                    job_id="job-1",
                    interested=True,
                    greeting_message=GREETING,
                )
            ],
            CREATED_AT,
        )

    row = conversation_of(database)
    assert (created, discarded) == (1, 0)
    assert row is not None
    assert (row.status, row.initiator, row.retry_count) == ("pending", "ai", 0)
    assert row.pending_message == GREETING


def test_sync_evaluations_discards_unsent_conversation(database: Database) -> None:
    seed_conversation(database)

    with database.session() as db_session:
        repositories = Repositories(db_session)
        created, discarded = repositories.conversations.sync_evaluations(
            [EvaluationItem(platform="boss", job_id="job-1", interested=False)],
            CREATED_AT,
        )

    assert (created, discarded) == (0, 1)
    assert conversation_of(database) is None


def test_sync_evaluations_keeps_sent_conversation(database: Database) -> None:
    seed_conversation(database, status="sent")

    with database.session() as db_session:
        repositories = Repositories(db_session)
        created, discarded = repositories.conversations.sync_evaluations(
            [EvaluationItem(platform="boss", job_id="job-1", interested=False)],
            CREATED_AT,
        )

    row = conversation_of(database)
    assert (created, discarded) == (0, 0)
    assert row is not None
    assert row.status == "sent"
