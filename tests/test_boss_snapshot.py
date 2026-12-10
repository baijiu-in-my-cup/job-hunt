from datetime import datetime
from typing import Literal

from job_hunt.schemas import BossChatSnapshot, ChatMessage

SENT_AT = datetime(2026, 12, 10, 6, 0, 0)
MESSAGE = "您好，我对这个岗位很感兴趣"


def make_message(sender: Literal["me", "hr"], content: str) -> ChatMessage:
    return ChatMessage(sender=sender, content=content, created_at=SENT_AT)


def test_empty_history_still_needs_sending() -> None:
    snapshot = BossChatSnapshot.from_history("job-1", messages=[], greeting=MESSAGE)

    assert (snapshot.status, snapshot.initiator) == ("pending", "ai")


def test_own_message_matching_greeting_counts_as_sent() -> None:
    history = [make_message("me", MESSAGE)]
    snapshot = BossChatSnapshot.from_history(
        "job-1", messages=history, greeting=MESSAGE
    )

    assert (snapshot.status, snapshot.initiator) == ("sent", "ai")


def test_own_message_differing_means_human_spoke() -> None:
    history = [make_message("me", "我之前问过这个岗位")]
    snapshot = BossChatSnapshot.from_history(
        "job-1", messages=history, greeting=MESSAGE
    )

    assert (snapshot.status, snapshot.initiator) == ("pending", "human")


def test_hr_spoke_first_leaves_ai_out() -> None:
    history = [make_message("hr", "你好，方便发一份简历吗")]
    snapshot = BossChatSnapshot.from_history(
        "job-1", messages=history, greeting=MESSAGE
    )

    assert (snapshot.status, snapshot.initiator) == ("pending", "hr")


def test_hr_first_stays_pending_even_if_greeting_present() -> None:
    history = [make_message("hr", "你好"), make_message("me", MESSAGE)]
    snapshot = BossChatSnapshot.from_history(
        "job-1", messages=history, greeting=MESSAGE
    )

    assert (snapshot.status, snapshot.initiator) == ("pending", "hr")
