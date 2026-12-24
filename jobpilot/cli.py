"""The command line. Thin on purpose: the work happens in pipeline.py."""

import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from . import JobPilotError, config, db, logs, pipeline
from .fetch import Fetcher
from .sources.base import to_text
from .sources.detect import find_boards

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)
out = Console(markup=False, emoji=False, highlight=False)  # job titles are untrusted text, not markup


def _open():
    home = config.home()
    cfg = config.load(home / "config.yaml")  # first, so a wrong folder fails before anything is created
    logs.setup(home / "data" / "jobpilot.log")
    return cfg, closing(db.connect(home / "data" / "jobpilot.db"))


@app.command()
def scan(company: Annotated[str | None, typer.Option(help="Only companies whose name or board matches.")] = None):
    """Fetch open jobs from the companies in config.yaml."""
    cfg, database = _open()
    chosen = pipeline.pick(cfg.companies, company)
    results = []
    with database as conn, Fetcher() as fetcher:
        for r in pipeline.scan(conn, fetcher, chosen):
            results.append(r)
            status = f"failed: {r.error}" if r.error else f"{r.found:>5} jobs {r.new:>5} new {r.closed:>4} closed"
            out.print(f"{r.company:<20} {status}", soft_wrap=True)
    failed = [r for r in results if r.error]
    if results:
        totals = f"{sum(r.found for r in results)} jobs, {sum(r.new for r in results)} new"
        out.print(f"\n{len(results) - len(failed)} of {len(results)} boards scanned: {totals}.")
    if by_hand := [c.name for c in chosen if c.platform == "manual"]:
        out.print(f"No board to scan for {', '.join(by_hand)}. Add their jobs with: jobpilot add LINK", soft_wrap=True)
    if failed and len(failed) == len(results):
        raise typer.Exit(1)


@app.command()
def jobs(
    city: Annotated[str | None, typer.Option(help="For example bangalore (also finds Bengaluru).")] = None,
    company: Annotated[str | None, typer.Option(help="Part of the company name.")] = None,
    search: Annotated[str | None, typer.Option(help="Part of the job title.")] = None,
    days: Annotated[int | None, typer.Option(help="Only jobs first seen in the last N days.")] = None,
    closed: Annotated[bool, typer.Option("--closed", help="Include jobs that are no longer listed.")] = False,
    limit: Annotated[int, typer.Option(help="How many to show.")] = 50,
):
    """List saved jobs, newest first."""
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat() if days is not None else None
    _, database = _open()
    with database as conn:
        rows = db.find_jobs(conn, city=city, company=company, search=search, since=since, closed=closed, limit=limit)
    if not rows:
        out.print("No matching jobs. Run: jobpilot scan")
        return
    table = Table("ID", "Company", "Title", "Location", "Posted", "Status")
    for r in rows:
        state = r["status"] + (" (closed)" if r["closed_at"] else "")
        table.add_row(str(r["id"]), r["company"], r["title"], r["location"] or "", r["posted_on"] or "", state)
    out.print(table)
    out.print(f"Showing {len(rows)} of {rows[0]['total']}.")


@app.command()
def show(job_id: int):
    """Show one saved job with its full text."""
    _, database = _open()
    with database as conn:
        job = db.get_job(conn, job_id)
    for key in job.keys():
        if key != "description" and job[key] is not None:
            out.print(f"{key + ':':<17}{job[key]}", soft_wrap=True)
    out.print("\n" + (to_text(job["description"]) or "No job text saved."), soft_wrap=True)


@app.command()
def add(
    url: Annotated[str | None, typer.Argument(help="Link to the job.")] = None,
    text: Annotated[typer.FileText | None, typer.Option(help="File with the job text, or - to read a paste.")] = None,
    company: Annotated[str | None, typer.Option(help="Needed when the page does not name it.")] = None,
    title: Annotated[str | None, typer.Option(help="Needed with --text.")] = None,
):
    """Add one job by hand, from a link or pasted text."""
    cfg, database = _open()
    with database as conn, Fetcher() as fetcher:
        job, is_new = pipeline.add(conn, fetcher, cfg, url, text.read() if text else None, company, title)
    out.print(f"{'Added' if is_new else 'Already saved as'} job {job['id']}: {job['title']} at {job['company']}", soft_wrap=True)


@app.command()
def detect(
    name: Annotated[str, typer.Argument(help="Company name.")],
    website: Annotated[str | None, typer.Option(help="The company's site. Makes the answer certain.")] = None,
):
    """Find which job board a company uses, as a line for config.yaml."""
    with Fetcher() as fetcher:
        boards = find_boards(fetcher, name, website)
    for b in boards:
        out.print(f"- {{name: {name}, platform: {b.platform}, token: {b.token}}}", soft_wrap=True)
        certainty = "linked from its site" if b.confirmed else "GUESSED from the name, check it is the right company"
        out.print(f"    {b.jobs} jobs, {certainty}. Example: {b.example}", soft_wrap=True)
    if not boards:
        out.print(f"No supported board found. Use: - {{name: {name}, platform: manual}}", soft_wrap=True)


def run() -> None:
    try:
        app()
    except JobPilotError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
