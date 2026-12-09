import argparse
import pathlib

import pytest
from pydantic import ValidationError

from job_hunt.config import JobHuntConfig

TOML_TEXT = """\
cdp_endpoint_url = "http://127.0.0.1:9999"

[collect]
city = "深圳"
education = "硕士"
"""


def test_build_falls_back_to_model_defaults(tmp_path: pathlib.Path) -> None:
    config = JobHuntConfig.build(toml_path=tmp_path / "missing.toml")
    assert config.collect.city == "广州"
    assert config.cdp_endpoint_url == "http://127.0.0.1:9222"


def test_build_merges_section_across_three_layers(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text(TOML_TEXT, encoding="utf-8")
    cli_args = argparse.Namespace(section="collect", city="北京")
    config = JobHuntConfig.build(toml_path=toml_path, cli_args=cli_args)
    assert config.collect.city == "北京"
    assert config.collect.education == "硕士"
    assert config.cdp_endpoint_url == "http://127.0.0.1:9999"
    assert config.collect.next_page_interval.min_seconds == 25.0


def test_build_rejects_unknown_key(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text('cities = ["广州"]\n', encoding="utf-8")
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=toml_path)


def test_cli_pair_overrides_interval(tmp_path: pathlib.Path) -> None:
    # AI: --next-page-interval 10 20 落到 Namespace 是一对值，TimeInterval 需按 min/max 拆开
    cli_args = argparse.Namespace(section="collect", next_page_interval=[10.0, 20.0])
    config = JobHuntConfig.build(toml_path=tmp_path / "missing.toml", cli_args=cli_args)
    assert config.collect.next_page_interval.min_seconds == 10.0
    assert config.collect.next_page_interval.max_seconds == 20.0


def test_cli_pair_rejects_inverted_range(tmp_path: pathlib.Path) -> None:
    cli_args = argparse.Namespace(section="collect", next_page_interval=[45.0, 25.0])
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=tmp_path / "missing.toml", cli_args=cli_args)
