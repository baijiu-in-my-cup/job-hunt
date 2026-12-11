import json
from enum import StrEnum

from loguru import logger
from pydantic import BaseModel, Field
from rebrowser_playwright.async_api import BrowserContext
from rebrowser_playwright.async_api import Error as PlaywrightError


class Verdict(StrEnum):
    CLEAN = "clean"  # 检测项正常，未发现自动化特征
    INCONCLUSIVE = "inconclusive"  # 无法判定
    WEAK_SIGNAL = "weak_signal"  # 弱信号
    LEAK_DETECTED = "leak_detected"  # 明确泄漏


class DetectorError(Exception):
    def __init__(self, report: DetectionReport, message: str = "检测不通过") -> None:
        super().__init__(message)
        self.report = report

    def __str__(self) -> str:
        return f"{self.args[0]}:\n{self.report.model_dump_json(indent=2)}"


class Detection(BaseModel):
    type: str = Field(description="检测项标识，如 runtimeEnableLeak")
    rating: float = Field(
        description="站点评级：负数为通过，0 未触发或无法判定，0.5 弱信号，>=1 明确泄漏"
    )
    note: str = Field(default="", description="站点给出的说明文本")

    @property
    def verdict(self) -> Verdict:
        if self.rating < 0:
            return Verdict.CLEAN
        if self.rating >= 1:
            return Verdict.LEAK_DETECTED
        if self.rating > 0:
            return Verdict.WEAK_SIGNAL
        return Verdict.INCONCLUSIVE


class DetectionReport(BaseModel):
    detections: list[Detection] = Field(
        default_factory=list,
        description="全部检测项",
    )

    def __bool__(self) -> bool:
        return bool(self.detections)

    def except_to_be_passed(self) -> None:
        failed = DetectionReport(
            detections=[
                item
                for item in self.detections
                if item.verdict in (Verdict.LEAK_DETECTED, Verdict.WEAK_SIGNAL)
            ]
        )
        if failed:
            raise DetectorError(report=failed)


async def rebrowser_detector(browser_context: BrowserContext) -> None:
    page = await browser_context.new_page()
    try:
        await page.goto(
            url="https://bot-detector.rebrowser.net/", wait_until="domcontentloaded"
        )
        detections_json_locator = page.locator("#detections-json")
        await detections_json_locator.wait_for(state="visible")
        raw_input_value = await detections_json_locator.input_value()
        payload = json.loads(raw_input_value)
        DetectionReport(
            detections=[Detection.model_validate(item) for item in payload]
        ).except_to_be_passed()
    finally:
        try:
            await page.close()
        except PlaywrightError as exc:
            logger.warning(f"检测页关闭失败：{exc}")
