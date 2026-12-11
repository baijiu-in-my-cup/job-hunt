from unittest.mock import Mock

from job_hunt.platforms.boss import BossPage
from job_hunt.platforms.job51 import Job51Page
from job_hunt.platforms.manager import PlatformsManager
from job_hunt.schemas import PlatformEnum


def test_manager_exposes_both_facades() -> None:
    manager = PlatformsManager(Mock())

    assert isinstance(manager.boss, BossPage)
    assert isinstance(manager.job51, Job51Page)


def test_manager_indexes_by_platform() -> None:
    manager = PlatformsManager(Mock())

    assert manager[PlatformEnum.BOSS] is manager.boss
    assert manager[PlatformEnum.JOB51] is manager.job51
