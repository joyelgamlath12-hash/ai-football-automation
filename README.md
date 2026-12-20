# AI Football Automation — Version 3

A zero-cost GitHub Actions workflow that collects football RSS news and creates categorized reports and short-form content drafts.

## Version 3 features

- Collects RSS stories from BBC Sport, ESPN Soccer and Sky Sports Football.
- Removes duplicate stories.
- Classifies stories as match results, previews/predictions, or general football news/analysis using transparent text rules.
- Detects a score pattern when it appears in the RSS headline or description. It does not guess which team the score belongs to.
- Creates Markdown and JSON reports.
- Creates a 30-second vertical video script in three 10-second segments, social captions and hashtags.
- Uploads the output folder as a GitHub Actions artifact for seven days.
- Uses no paid API key or server.

## Run it

1. Open the repository's **Actions** tab.
2. Select **AI Football Automation**.
3. Click **Run workflow** and confirm.
4. Open the completed run and download the **football-reports** artifact.
5. Open `football-report-*.md` and `content-pack-*.md`.

## Important limitations

The classification and score detection are rule-based. They are not a large-language-model AI, verified match-data feed, or tactical/event analysis. RSS descriptions may omit details or contain ambiguous score text. Team order, scorers, goal times and match facts must be checked against the linked original report before publishing.

This workflow does not generate video files, voiceovers, download broadcast footage, or publish to YouTube, Facebook or Instagram. Those are later stages. Platform publishing requires eligible accounts, app permissions and access tokens. Store credentials only in **Settings → Secrets and variables → Actions**, never in source code.

Use footage you own or are licensed to publish. Do not present AI-generated scenes as authentic match footage. GitHub Actions is scheduled job hosting, not an always-on server; scheduled runs may be delayed and usage is subject to GitHub plan limits.

## Project files

- `main.py` — RSS collection, categorization, reports and content-pack drafts.
- `requirements.txt` — Python dependency list.
- `.github/workflows/football.yml` — scheduled GitHub Actions workflow.
