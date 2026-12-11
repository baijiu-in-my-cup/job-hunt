import argparse
import pathlib

import pytest
from pydantic import ValidationError

from job_hunt.config import JobHuntConfig
from job_hunt.schemas import PlatformEnum

TOML_TEXT = """\
cdp_endpoint_url = "http://127.0.0.1:9999"

[collect.boss]
city = "深圳"
education = "硕士"
"""


def test_build_falls_back_to_model_defaults(tmp_path: pathlib.Path) -> None:
    config = JobHuntConfig.build(toml_path=tmp_path / "missing.toml")
    assert config.collect.boss.city == "广州"
    assert config.cdp_endpoint_url == "http://127.0.0.1:9222"


def test_build_merges_section_across_three_layers(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text(TOML_TEXT, encoding="utf-8")
    cli_args = argparse.Namespace(section="collect.boss", city="北京")
    config = JobHuntConfig.build(toml_path=toml_path, cli_args=cli_args)
    assert config.collect.boss.city == "北京"
    assert config.collect.boss.education == "硕士"
    assert config.cdp_endpoint_url == "http://127.0.0.1:9999"
    assert config.collect.boss.next_page_interval.min_seconds == 25.0


def test_build_rejects_unknown_key(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text('cities = ["广州"]\n', encoding="utf-8")
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=toml_path)


def test_cli_override_does_not_touch_interval(tmp_path: pathlib.Path) -> None:
    # AI: 间隔只走配置文件，命令行没有对应参数，采集页码覆盖不应波及间隔
    cli_args = argparse.Namespace(section="collect.boss", page_end=3)
    config = JobHuntConfig.build(toml_path=tmp_path / "missing.toml", cli_args=cli_args)
    assert config.collect.boss.page_end == 3
    assert config.collect.boss.next_page_interval.min_seconds == 25.0


def test_toml_sets_interval(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text(
        "[collect.boss.next_page_interval]\nmin_seconds = 10.0\nmax_seconds = 20.0\n",
        encoding="utf-8",
    )
    config = JobHuntConfig.build(toml_path=toml_path)
    assert config.collect.boss.next_page_interval.min_seconds == 10.0
    assert config.collect.boss.next_page_interval.max_seconds == 20.0


def test_toml_rejects_inverted_interval(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text(
        "[collect.boss.next_page_interval]\nmin_seconds = 45.0\nmax_seconds = 25.0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=toml_path)


def test_collect_interval_upper_bound(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text(
        "[collect.boss.next_page_interval]\nmin_seconds = 30.0\nmax_seconds = 120.0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=toml_path)


def test_greeting_interval_upper_bound(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text(
        "[deliver.greeting_interval]\nmin_seconds = 60.0\nmax_seconds = 600.0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=toml_path)


def test_toml_accepts_chinese_filters(tmp_path: pathlib.Path) -> None:
    # AI: 筛选条件收中文名，城市在构造配置时转成代码表
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text(TOML_TEXT, encoding="utf-8")
    config = JobHuntConfig.build(toml_path=toml_path)
    assert config.collect.boss.city == "深圳"
    assert config.collect.boss.education == "硕士"


def test_toml_rejects_unknown_city(tmp_path: pathlib.Path) -> None:
    # AI: 非法城市在构造配置时就报错，不必等到访问 url 才发现
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text('[collect.boss]\ncity = "苏州"\n', encoding="utf-8")
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=toml_path)


def test_collect_url_uses_code_tables(tmp_path: pathlib.Path) -> None:
    config = JobHuntConfig.build(toml_path=tmp_path / "missing.toml")
    assert config.collect.boss.url == (
        "https://www.zhipin.com/web/geek/jobs?query=&city=101280100&degree=203"
    )


def test_storage_states_default_has_both_platforms(tmp_path: pathlib.Path) -> None:
    config = JobHuntConfig.build(toml_path=tmp_path / "missing.toml")
    assert set(config.storage_states) == {PlatformEnum.BOSS, PlatformEnum.JOB51}


def test_storage_states_dot_keys_build_directly(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hun.toml"
    toml_path.write_text(
        'storage_states.boss = "browser-storage-state/custom-boss.json"\n'
        'storage_states.job51 = "browser-storage-state/custom-job51.json"\n',
        encoding="utf-8",
    )
    config = JobHuntConfig.build(toml_path=toml_path)
    assert config.storage_states[PlatformEnum.BOSS].name == "custom-boss.json"
    assert config.storage_states[PlatformEnum.JOB51].name == "custom-job51.json"


def test_storage_states_rejects_unknown_platform(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hun.toml"
    toml_path.write_text('storage_states.zhipin = "x.json"\n', encoding="utf-8")
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=toml_path)
