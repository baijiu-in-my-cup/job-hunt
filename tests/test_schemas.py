from datetime import datetime

import pytest
from pydantic import ValidationError

from job_hunt.schemas import Conversation, EvaluationItem, JobPosting, PlatformEnum

NOW = datetime(2026, 12, 11, 9, 0, 0)


def test_job_posting_platform_has_no_default() -> None:
    # AI: 默认值 "51job" 是迁移残留，留着会让漏传 platform 的调用方悄悄写进错误平台
    assert JobPosting.model_fields["platform"].is_required()


def test_unknown_platform_rejected_before_database() -> None:
    with pytest.raises(ValidationError, match="boss"):
        JobPosting(
            platform="zhipin",
            job_id="job-1",
            title="Python 后端工程师",
            first_seen_at=NOW,
            last_seen_at=NOW,
        )


def test_platform_accepts_plain_string_value() -> None:
    # AI: 传入值（而非成员）也要构造成成员，CLI 与配置文件按字符串传入才无需改动
    posting = JobPosting(
        platform="boss",
        job_id="job-1",
        title="Python 后端工程师",
        first_seen_at=NOW,
        last_seen_at=NOW,
    )
    assert posting.platform is PlatformEnum.BOSS
    assert posting.model_dump(mode="json")["platform"] == "boss"


def test_evaluation_and_conversation_share_platform_type() -> None:
    item = EvaluationItem(platform="boss", job_id="job-1", interested=False)
    conversation = Conversation(
        platform="boss",
        job_id="job-1",
        status="pending",
        initiator="ai",
        created_at=NOW,
        updated_at=NOW,
    )
    assert item.platform is PlatformEnum.BOSS
    assert conversation.platform is PlatformEnum.BOSS
