from rebrowser_playwright.async_api import Page

from job_hunt.platforms.boss import BossPage
from job_hunt.platforms.job51 import Job51Page
from job_hunt.schemas import PlatformEnum


class PlatformsManager:
    def __init__(self, page: Page) -> None:
        self.boss = BossPage(page)
        self.job51 = Job51Page(page)
        self._pages: dict[PlatformEnum, BossPage | Job51Page] = {
            PlatformEnum.BOSS: self.boss,
            PlatformEnum.JOB51: self.job51,
        }

    def __getitem__(self, platform: PlatformEnum) -> BossPage | Job51Page:
        return self._pages[platform]
