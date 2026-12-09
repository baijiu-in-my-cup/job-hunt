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
    assert config.collect.min_delay_seconds == 25.0


def test_build_rejects_unknown_key(tmp_path: pathlib.Path) -> None:
    toml_path = tmp_path / "job_hunt-boss.toml"
    toml_path.write_text('cities = ["广州"]\n', encoding="utf-8")
    with pytest.raises(ValidationError):
        JobHuntConfig.build(toml_path=toml_path)
