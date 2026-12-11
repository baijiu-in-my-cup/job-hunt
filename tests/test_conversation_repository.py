import pathlib
from collections.abc import Iterator
from datetime import datetime

import pytest

from job_hunt.database.models import ConversationModel, JobModel
from job_hunt.database.repositories import Repositories
from job_hunt.database.sqlite_engine import Database
from job_hunt.schemas import BossChatSnapshot, ChatMessage, PlatformEnum

GREETING = "您好，我对这个岗位很感兴趣"
CREATED_AT = datetime(2026, 12, 10, 6, 0, 0)


@pytest.fixture
def database(tmp_path: pathlib.Path) -> Iterator[Database]:
    with Database(f"sqlite:///{tmp_path / 'jobs.db'}") as opened:
        yield opened


def seed(database: Database, *, retry_count: int = 0) -> None:
    # AI: 话术由 eval-apply 写入，此处直接造一条已排队待发的会话
    with database.session() as session:
        session.add(
            ConversationModel(
                platform="boss",
                job_id="job-1",
                status="pending",
                initiator="ai",
                retry_count=retry_count,
                pending_message=GREETING,
                error=None,
                messages=[],
                created_at=CREATED_AT.isoformat(),
                updated_at=CREATED_AT.isoformat(),
            )
        )


def load(database: Database) -> ConversationModel:
    with database.session() as session:
        row = session.get(ConversationModel, ("boss", "job-1"))
    assert row is not None
    return row


def seed_job(database: Database) -> None:
    with database.session() as session:
        session.add(
            JobModel(
                platform="boss",
                job_id="job-1",
                title="Python 后端工程师",
                company_name="某某科技",
                job_url="https://www.zhipin.com/job_detail/job-1.html",
                first_seen_at=CREATED_AT.isoformat(),
                last_seen_at=CREATED_AT.isoformat(),
            )
        )


def test_save_sent_clears_greeting_and_retry(database: Database) -> None:
    seed(database, retry_count=2)
    snapshot = BossChatSnapshot(
        job_id="job-1",
        status="sent",
        initiator="ai",
        messages=[
            ChatMessage(sender="me", content=GREETING, created_at=CREATED_AT),
        ],
    )

    with database.session() as db_session:
        repositories = Repositories(db_session)
        repositories.conversations.save(PlatformEnum.BOSS, snapshot)

    row = load(database)
    assert (row.status, row.initiator) == ("sent", "ai")
    assert row.retry_count == 0
    assert row.pending_message == ""
    assert [item["content"] for item in row.messages] == [GREETING]


def test_save_failure_counts_retry_and_keeps_greeting(database: Database) -> None:
    seed(database, retry_count=1)
    snapshot = BossChatSnapshot(
        job_id="job-1", status="pending", initiator="ai", error="发送按钮不可用"
    )

    with database.session() as db_session:
        repositories = Repositories(db_session)
        repositories.conversations.save(PlatformEnum.BOSS, snapshot)

    row = load(database)
    assert (row.status, row.initiator) == ("pending", "ai")
    assert row.retry_count == 2
    assert row.pending_message == GREETING
    assert row.error == "发送按钮不可用"


def test_save_hr_first_clears_greeting_without_retry(database: Database) -> None:
    seed(database)
    snapshot = BossChatSnapshot(job_id="job-1", status="pending", initiator="hr")

    with database.session() as db_session:
        repositories = Repositories(db_session)
        repositories.conversations.save(PlatformEnum.BOSS, snapshot)

    row = load(database)
    assert (row.status, row.initiator) == ("pending", "hr")
    assert row.retry_count == 0
    assert row.pending_message == ""


def test_save_inserts_when_conversation_missing(database: Database) -> None:
    snapshot = BossChatSnapshot(job_id="job-1", status="pending", initiator="ai")

    with database.session() as db_session:
        repositories = Repositories(db_session)
        repositories.conversations.save(PlatformEnum.BOSS, snapshot)

    row = load(database)
    assert (row.status, row.initiator) == ("pending", "ai")
    assert row.created_at == row.updated_at


def test_to_deliver_returns_queued_conversation(database: Database) -> None:
    seed(database)

    with database.session() as db_session:
        repositories = Repositories(db_session)
        conversations = repositories.conversations.to_deliver(10, PlatformEnum.BOSS)

    assert [item.job_id for item in conversations] == ["job-1"]
    assert conversations[0].pending_message == GREETING


def test_to_deliver_order_is_stable_when_created_at_ties(database: Database) -> None:
    # AI: 同一批插入的 created_at 相同，rowid 兜底保证取数按入队顺序，不受执行计划影响
    job_ids = ["job-1", "job-2", "job-3"]
    stamped = CREATED_AT.isoformat()
    with database.session() as session:
        for job_id in job_ids:
            session.add(
                ConversationModel(
                    platform="boss",
                    job_id=job_id,
                    status="pending",
                    initiator="ai",
                    retry_count=0,
                    pending_message=GREETING,
                    error=None,
                    messages=[],
                    created_at=stamped,
                    updated_at=stamped,
                )
            )

    results = []
    for _ in range(2):
        with database.session() as db_session:
            conversations = Repositories(db_session).conversations.to_deliver(
                2, PlatformEnum.BOSS
            )
        results.append([item.job_id for item in conversations])

    assert results[0] == results[1] == job_ids[:2]


def test_to_deliver_excludes_hr_initiated(database: Database) -> None:
    seed(database)
    with database.session() as session:
        row = session.get(ConversationModel, ("boss", "job-1"))
        assert row is not None
        row.initiator = "hr"

    with database.session() as db_session:
        repositories = Repositories(db_session)
        assert repositories.conversations.to_deliver(10, PlatformEnum.BOSS) == []


def test_get_jobs_returns_only_existing(database: Database) -> None:
    seed_job(database)

    with database.session() as db_session:
        repositories = Repositories(db_session)
        jobs = repositories.jobs.get_jobs(
            platform=PlatformEnum.BOSS, job_ids=["job-1", "job-missing"]
        )

    assert [job.job_id for job in jobs] == ["job-1"]
    assert jobs[0].company_name == "某某科技"
