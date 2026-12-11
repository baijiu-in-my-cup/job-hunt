import json
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from job_hunt.platforms.job51.collect import CollectJob51Options, CollectWorker
from job_hunt.platforms.job51.raw_schemas import Job51CardData

CARD_JSON = json.dumps(
    {
        "jobId": "174482391",
        "jobTitle": "qc质检员",
        "jobSalary": "5.5-6.5千",
        "jobArea": "广州·从化区",
        "jobYear": "2年",
        "jobDegree": "中技/中专",
        "companyId": "2191965",
        "jobTime": "2026-12-11 15:25:26",
        "jobRank": "0",
    }
)


def test_card_data_maps_publish_time_to_second() -> None:
    data = Job51CardData.parse(CARD_JSON)
    job = data.to_job_posting(
        job_url="https://jobs.51job.com/guangzhou-chq/174482391.html",
        company_url="https://jobs.51job.com/guangzhou-chq/co2191965.html",
        company_name="广州亨龙智能装备",
        company_nature="民营",
        company_size="150-500人",
        description="工作内容",
        collected_from="https://jobs.51job.com/guangzhou/p1/",
    )
    assert job.platform == "job51"
    assert job.job_id == "174482391"
    assert job.publish_time == "2026-12-11 15:25:26"
    assert len(job.publish_time) == 19


def test_card_data_passes_none_through_to_job_posting() -> None:
    data = Job51CardData.parse(CARD_JSON)
    job = data.to_job_posting(
        job_url=None,
        company_url=None,
        company_name="广州亨龙智能装备",
        company_nature="民营",
        company_size="150-500人",
        description=None,
        collected_from="https://jobs.51job.com/guangzhou/p1/",
    )
    assert job.job_url is None
    assert job.company_url is None
    assert job.description is None


def test_card_data_rejects_missing_job_id() -> None:
    raw = json.dumps({"jobTitle": "岗位", "jobTime": "2026-12-11 15:25:26"})
    with pytest.raises(ValueError, match="字段不符"):
        Job51CardData.parse(raw)


def test_card_data_rejects_invalid_json() -> None:
    with pytest.raises(ValueError, match="不是合法 JSON"):
        Job51CardData.parse("not json")


def test_parse_tag_fields() -> None:
    worker = CollectWorker(Mock())
    fields = worker._parse_tag_fields("学历要求：本科|工作经验：3年|公司性质：民营")
    assert fields == {"学历要求": "本科", "工作经验": "3年", "公司性质": "民营"}


def test_url_uses_job51_path_segments() -> None:
    opts = CollectJob51Options(
        city="广州",
        publish_time="24小时内",
        education="本科",
        experience=["1-3年", "3-5年"],
    )
    assert opts.page_url(2) == "https://jobs.51job.com/guangzhou/rt0_ed04_we02_we03/p2/"


def test_url_default_has_no_filter_segments() -> None:
    opts = CollectJob51Options(city="深圳")
    assert opts.page_url(1) == "https://jobs.51job.com/shenzhen/p1/"


def test_next_page_interval_has_job51_default() -> None:
    opts = CollectJob51Options()
    assert opts.next_page_interval.min_seconds == 5.0
    assert opts.next_page_interval.max_seconds == 10.0
    assert opts.page_end >= opts.page_start


def test_collect_job51_rejects_unknown_city() -> None:
    # AI: 走 model_validate 传 dict，避开 ty 对构造器 kwarg 的 Literal 收窄，由 Pydantic 在运行时校验
    with pytest.raises(ValidationError):
        CollectJob51Options.model_validate({"city": "苏州"})
