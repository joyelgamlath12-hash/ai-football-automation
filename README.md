# AI Football Automation

A zero-cost starter that runs on GitHub Actions and collects football news, then creates structured reports and short-form social content drafts.

## What works now

- Manual run from the Actions tab and scheduled run every six hours (UTC).
- Collects RSS stories from BBC Sport, ESPN Soccer and Sky Sports Football.
- Removes duplicate stories and writes Markdown and JSON news reports.
- Creates Markdown and JSON content packs for each story, including a suggested 30-second vertical video script, caption and hashtags.
- Saves generated files as a downloadable GitHub Actions artifact for seven days.
- Requires no paid API key or server.

## Run it

1. Open the repository's **Actions** tab.
2. Select **AI Football Automation**.
3. Click **Run workflow** and confirm.
4. Open the completed run and download the **football-reports** artifact.
5. Open `content-pack-*.md` for the video script and social caption drafts.

## Important limitations

The content pack is generated with Python templates from RSS headlines and descriptions. It is **not** connected to a large-language-model AI, a verified match-data feed, or actual match-event analysis. It may not contain final scores, scorers or reliable timelines. Always check the linked original report before publishing.

This workflow does not generate video files, voiceovers, download broadcast footage, or publish to YouTube, Facebook or Instagram. Those are later stages. Platform publishing requires eligible accounts, app permissions and access tokens. Store credentials only in **Settings → Secrets and variables → Actions**, never in source code.

For highlights, use footage you own or are licensed to publish. This workflow does not download copyrighted match broadcasts. GitHub Actions is scheduled job hosting, not an always-on server; scheduled runs may be delayed and usage is subject to GitHub plan limits.

## Project files

- `main.py` — RSS collection, news reports and content-pack drafts.
- `requirements.txt` — Python dependency list.
- `.github/workflows/football.yml` — scheduled GitHub Actions workflow.
