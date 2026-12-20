# AI Football Automation

A zero-cost starter for scheduled football-news collection using GitHub Actions and Python.

## What works now

- Runs manually from the Actions tab.
- Runs automatically every six hours (UTC).
- Collects football news from BBC Sport, ESPN Soccer and Sky Sports RSS feeds.
- Removes duplicate stories and creates Markdown and JSON reports.
- Saves each run's reports as a downloadable GitHub Actions artifact for seven days.
- Requires no paid API key or server.

## Run it

1. Open the repository's **Actions** tab.
2. Select **AI Football Automation**.
3. Click **Run workflow** and confirm.
4. Open the completed run and download the **football-reports** artifact.

## Important limitations

This version is an automated news collector and report generator. It does not yet create match-highlight videos, download broadcast footage, generate AI narration, or publish to YouTube, Facebook or Instagram.

Social publishing requires the relevant platform accounts, app permissions and access tokens. Do not put passwords or tokens in source files. If credentials are added later, store them in **Settings → Secrets and variables → Actions**. Platform API access and publishing eligibility may change, and some services may require approval.

For highlight videos, use footage you own or are licensed to publish. This workflow intentionally does not download copyrighted match broadcasts.

## Project files

- `main.py` — RSS collection and report generation.
- `requirements.txt` — Python dependency list.
- `.github/workflows/football.yml` — scheduled GitHub Actions workflow.
