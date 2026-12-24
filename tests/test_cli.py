import json

import pytest
from conftest import load
from typer.testing import CliRunner

from jobpilot import cli

SARVAM = "https://api.ashbyhq.com/posting-api/job-board/sarvam"


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBPILOT_HOME", str(tmp_path))
    monkeypatch.setenv("COLUMNS", "200")
    (tmp_path / "config.yaml").write_text("companies: [{name: Sarvam AI, platform: ashby, token: sarvam}, {name: Google}]")
    return lambda *args, **kwargs: CliRunner().invoke(cli.app, list(args), catch_exceptions=False, **kwargs)


def test_scan_then_list_then_show(api, run, tmp_path):
    data = load("ashby_sarvam")
    data["jobs"][0]["location"] = "Bengaluru"  # the other one is in Delhi
    api.get(SARVAM).respond(json=data)
    result = run("scan", "--company", "sarvam")
    assert result.exit_code == 0 and "2 new" in result.output
    listing = run("jobs", "--city", "bangalore").output
    assert "Engagement Manager" in listing and "Showing 1 of 1." in listing
    shown = run("show", "1").output
    assert "company:" in shown and "<p" not in shown
    entries = [json.loads(line) for line in (tmp_path / "data" / "jobpilot.log").read_text().splitlines()]
    assert any(e["event"] == "scanned" and e["new"] == 2 for e in entries)


def test_scan_reports_failure_and_manual_companies(api, run):
    api.get(SARVAM).respond(404)
    result = run("scan")
    assert result.exit_code == 1
    assert "failed: HTTP 404" in result.output and "No board to scan for Google" in result.output


def test_titles_are_printed_as_plain_text(run):
    run("add", "--text", "-", "--company", "Acme", "--title", "[red]Dev[/red]", input="Some job text")
    assert "[red]Dev[/red]" in run("jobs").output


def test_errors_are_one_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("JOBPILOT_HOME", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["jobpilot", "jobs"])
    with pytest.raises(SystemExit) as stopped:
        cli.run()
    error = capsys.readouterr().err
    assert stopped.value.code == 1 and error.startswith("Error: ") and "Traceback" not in error
    assert not (tmp_path / "data").exists()  # a wrong folder is left untouched
