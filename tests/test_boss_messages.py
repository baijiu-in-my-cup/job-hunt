from job_hunt.platforms.boss.delivery import ChatWorker

BOSS_UID = 12230063
GEEK_UID = 593563284


def _text(*, uid: int, content: str, ts: int) -> dict[str, object]:
    return {
        "type": 1,
        "time": ts,
        "from": {"uid": uid},
        "body": {"text": content},
    }


def _payload(*messages: dict[str, object]) -> dict[str, object]:
    return {"zpData": {"messages": list(messages)}}


def test_ignores_cards_and_reads_text_body() -> None:
    # type=3/4 是职位卡片与系统推广，body 结构与文本消息不同，不能被当作正文
    payload = _payload(
        {"type": 3, "time": 1, "from": {"uid": BOSS_UID}, "body": {"jobDesc": {}}},
        {"type": 4, "time": 2, "from": {"uid": BOSS_UID}, "body": {"articles": []}},
        _text(uid=GEEK_UID, content="我方话术", ts=1796867293615),
    )

    messages = ChatWorker._parse_messages(payload, boss_uid=BOSS_UID)

    assert len(messages) == 1
    assert messages[0].sender == "me"
    assert messages[0].content == "我方话术"


def test_direction_follows_sender_uid() -> None:
    # received 字段在系统卡片与我方消息上恒为 true，方向只能由 from.uid 判定
    payload = _payload(
        _text(uid=BOSS_UID, content="HR 先开口", ts=1796867287445),
        _text(uid=GEEK_UID, content="我方回复", ts=1796867293615),
    )

    messages = ChatWorker._parse_messages(payload, boss_uid=BOSS_UID)

    assert [m.sender for m in messages] == ["hr", "me"]


def test_drops_blank_text() -> None:
    payload = _payload(_text(uid=GEEK_UID, content="   ", ts=1796867293615))

    assert ChatWorker._parse_messages(payload, boss_uid=BOSS_UID) == []
