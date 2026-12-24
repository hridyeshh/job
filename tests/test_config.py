from pathlib import Path

import pytest

from jobpilot.config import ConfigError, load


def write(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text)
    return path


def test_example_config_is_valid_and_has_the_seed_companies():
    cfg = load(Path(__file__).parent.parent / "config.example.yaml")
    platform = {c.name: c.platform for c in cfg.companies}
    assert [platform[n] for n in ("Google", "Amazon", "Netflix", "Pinterest", "Jane Street")] == ["manual", "amazon", "manual", "greenhouse", "greenhouse"]
    amazon = next(c for c in cfg.companies if c.name == "Amazon")
    assert (amazon.queries, amazon.locations) == (cfg.profile.target_roles, cfg.profile.locations)


@pytest.mark.parametrize(("text", "message"), [
    ("profile: {emial: x}", "profile.emial"),
    ("companies: [{name: Acme, platform: lever}]", 'jobpilot detect "Acme"'),
    ("companies: [{name: Acme}, {name: ACME}]", "listed twice: acme"),
    ("profile: [", "not valid YAML"),
])
def test_mistakes_are_explained(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load(write(tmp_path, text))


def test_missing_file_says_how_to_start(tmp_path):
    with pytest.raises(ConfigError, match="Copy config.example.yaml"):
        load(tmp_path / "config.yaml")


def test_unquoted_phone_number_works(tmp_path):
    assert load(write(tmp_path, "profile: {phone: 9800000000}")).profile.phone == "9800000000"
