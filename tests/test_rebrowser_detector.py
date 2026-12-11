import asyncio
import json
from typing import cast

import pytest
from rebrowser_playwright.async_api import BrowserContext
from rebrowser_playwright.async_api import Error as PlaywrightError

from job_hunt.rebrowser_detector import (
    Detection,
    DetectionReport,
    DetectorError,
    Verdict,
    rebrowser_detector,
)

DETECTIONS = [
    {"type": "runtimeEnableLeak", "rating": -1, "note": "clean"},
    {"type": "popupBlocking", "rating": 0.5, "note": "weak"},
    {"type": "cdpBindingGlobals", "rating": 1, "note": "leaked"},
]


def report_of(*ratings: float) -> DetectionReport:
    return DetectionReport(
        detections=[
            Detection(type=f"item{index}", rating=rating)
            for index, rating in enumerate(ratings)
        ]
    )


class _FakeLocator:
    def __init__(self, *, value: str) -> None:
        self._value = value

    async def wait_for(self, *, state: str) -> None:
        return None

    async def input_value(self) -> str:
        return self._value


class _FakePage:
    def __init__(self, *, payload: str, close_error: Exception | None = None) -> None:
        self._payload = payload
        self._close_error = close_error
        self.closed = False

    async def goto(self, *, url: str, wait_until: str) -> None:
        return None

    def locator(self, selector: str) -> _FakeLocator:
        return _FakeLocator(value=self._payload)

    async def close(self) -> None:
        self.closed = True
        if self._close_error is not None:
            raise self._close_error


class _FakeContext:
    def __init__(self, *, page: _FakePage) -> None:
        self._page = page

    async def new_page(self) -> _FakePage:
        return self._page


def context_of(
    *,
    payload: str,
    close_error: Exception | None = None,
) -> tuple[BrowserContext, _FakePage]:
    page = _FakePage(payload=payload, close_error=close_error)
    return cast(BrowserContext, _FakeContext(page=page)), page


@pytest.mark.parametrize(
    ("rating", "verdict"),
    [
        (-1, Verdict.CLEAN),
        (-0.5, Verdict.CLEAN),
        (0, Verdict.INCONCLUSIVE),
        (0.1, Verdict.WEAK_SIGNAL),
        (0.5, Verdict.WEAK_SIGNAL),
        (0.999, Verdict.WEAK_SIGNAL),
        (1, Verdict.LEAK_DETECTED),
        (2, Verdict.LEAK_DETECTED),
    ],
)
def test_verdict_follows_rating(rating: float, verdict: Verdict) -> None:
    assert Detection(type="item", rating=rating).verdict is verdict


def test_gate_passes_clean_and_inconclusive() -> None:
    report_of(-1, 0).except_to_be_passed()
    DetectionReport().except_to_be_passed()


def test_gate_raises_with_failed_items_only() -> None:
    report = report_of(-1, 0, 0.5, 1)
    with pytest.raises(DetectorError) as exc_info:
        report.except_to_be_passed()
    assert [item.type for item in exc_info.value.report.detections] == [
        "item2",
        "item3",
    ]


def test_detector_error_renders_message_then_report() -> None:
    report = report_of(1)
    error = DetectorError(report)
    assert error.report is report
    message, _, payload = str(error).partition("\n")
    assert message == "检测不通过:"
    assert json.loads(payload) == report.model_dump()


def test_detector_error_accepts_custom_message() -> None:
    error = DetectorError(report_of(1), "自定义原因")
    assert str(error).startswith("自定义原因:\n")


def test_detector_parses_payload_and_closes_page() -> None:
    context, page = context_of(payload=json.dumps(DETECTIONS))
    with pytest.raises(DetectorError) as exc_info:
        asyncio.run(rebrowser_detector(context))
    assert page.closed
    assert [
        (item.type, item.rating, item.note) for item in exc_info.value.report.detections
    ] == [
        ("popupBlocking", 0.5, "weak"),
        ("cdpBindingGlobals", 1.0, "leaked"),
    ]


def test_detector_ignores_unknown_payload_fields() -> None:
    payload = json.dumps([{**DETECTIONS[2], "extra": "ignored"}])
    context, _ = context_of(payload=payload)
    with pytest.raises(DetectorError) as exc_info:
        asyncio.run(rebrowser_detector(context))
    assert [item.type for item in exc_info.value.report.detections] == [
        "cdpBindingGlobals"
    ]


def test_detector_closes_page_when_payload_unparsable() -> None:
    context, page = context_of(payload="")
    with pytest.raises(json.JSONDecodeError):
        asyncio.run(rebrowser_detector(context))
    assert page.closed


def test_detector_keeps_original_error_when_close_fails() -> None:
    context, page = context_of(payload="", close_error=PlaywrightError("close failed"))
    with pytest.raises(json.JSONDecodeError):
        asyncio.run(rebrowser_detector(context))
    assert page.closed
