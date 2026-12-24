# JobPilot

A job application assistant that runs on your own laptop. It scans company job boards and keeps every job in a local database. Later phases match jobs to your GitHub projects, tailor your resume, find who to contact, and sync it all to a Google Sheet.

**Status:** phase 1 of 6 (scanning) is built.

## Setup

Needs Python 3.12 on macOS or Ubuntu.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp config.example.yaml config.yaml   # your profile and companies
cp .env.example .env                 # your API keys
```

Put real keys only in `.env`. Git ignores `.env` and `config.yaml`, but it does commit the two example files.

Phase 3 will also need LaTeX:

- macOS: `brew install --cask basictex`
- Ubuntu: `sudo apt install texlive-latex-extra latexmk`

## Commands

```bash
jobpilot scan                                   # every company in config.yaml
jobpilot scan --company sarvam                  # just one
jobpilot jobs --city bangalore --search engineer
jobpilot jobs --days 1                          # first seen in the last day
jobpilot show 12                                # one job with its full text
jobpilot add https://jobs.lever.co/acme/...     # add a job by link
pbpaste | jobpilot add LINK --text - --title "Engineer" --company Google   # or paste its text
jobpilot detect "Acme" --website https://acme.com   # which board does a company use?
```

Run them from this folder, or set `JOBPILOT_HOME` to it.

## config.yaml

| Key | Meaning |
|---|---|
| `profile.name`, `email`, `phone`, `linkedin`, `github` | Your details. `github` is the username only. |
| `profile.years_of_experience` | A number, for example `2.5`. Used from phase 2. |
| `profile.target_roles` | Job titles you want. Amazon is searched for these. |
| `profile.locations` | Cities, including any abroad. Amazon is searched in these. |
| `profile.open_to_remote` | `true` or `false`. Used from phase 2. |
| `profile.min_salary` | Yearly minimum per currency, for example `{INR: 2000000, USD: 90000}`. Used from phase 2. |
| `companies[].name` | Must be unique. Jobs are stored under it, so renaming a company starts it afresh. |
| `companies[].platform` | `greenhouse`, `lever`, `ashby`, `amazon` or `manual` (the default). |
| `companies[].token` | The company's name on that platform. `jobpilot detect` finds it. |
| `companies[].website` | Optional. Lets `jobpilot add` recognise the company from a link. |
| `companies[].queries`, `locations` | Amazon only. Override `target_roles` and `locations`. |

## Good to know

- **Guessed boards:** without `--website`, `detect` can only try the company's name, and other firms may share it. Check the example job before you add the line.
- **Closed jobs:** a job that leaves its board is marked closed and hidden, unless you pass `--closed`. Your status for it is kept.
- **Politeness:** JobPilot follows each site's robots.txt, sends one request at a time per site, and waits 0.3 seconds between them, or longer if the site asks.
- **Amazon** has no official API. JobPilot uses the site's own search and keeps the newest 100 matches per role, so it can break without notice.
- **Google, Netflix, Swiggy and Freshworks** are not scanned. Add their jobs with `jobpilot add`. The last two use SmartRecruiters, whose robots.txt blocks automated reading.
- **Files:** jobs are in `data/jobpilot.db`, logs (one JSON object per line) in `data/jobpilot.log`.

## Tests

```bash
pytest
```

They use recorded API replies in `tests/fixtures` and never touch the network.
