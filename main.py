import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests

FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "ESPN Soccer": "https://www.espn.com/espn/rss/soccer/news",
    "Sky Sports Football": "https://www.skysports.com/rss/12040",
}
HEADERS = {"User-Agent": "AI-Football-Automation/2.0"}
KEYWORDS = (
    "premier league", "la liga", "champions league", "europa league",
    "conference league", "bundesliga", "serie a", "ligue 1", "world cup",
    "football", "soccer", "transfer", "goal", "manager", "uefa", "fifa",
    "arsenal", "chelsea", "liverpool", "manchester", "barcelona",
    "real madrid", "bayern", "psg", "inter", "milan",
)

def clean_html(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", value).strip()

def parse_date(value):
    if not value:
        return ""
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return value

def is_football_story(title, description):
    content = (title + " " + description).lower()
    return any(word in content for word in KEYWORDS)

def collect_news():
    session = requests.Session()
    session.headers.update(HEADERS)
    collected, failures = [], []
    for source, url in FEEDS.items():
        try:
            response = session.get(url, timeout=25)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            for item in root.findall(".//item")[:20]:
                title = clean_html(item.findtext("title", "Untitled"))
                link = (item.findtext("link", "") or "").strip()
                description = clean_html(item.findtext("description", ""))
                published = parse_date(item.findtext("pubDate", ""))
                if title and is_football_story(title, description):
                    collected.append({
                        "source": source, "title": title,
                        "description": description, "link": link,
                        "published": published,
                    })
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            failures.append(f"{source}: {exc}")
            print(f"Feed warning - {source}: {exc}")
    unique = {}
    for item in collected:
        unique[item["link"] or item["title"].lower()] = item
    return list(unique.values()), failures

def make_content_pack(item):
    title = item["title"].strip()
    description = item["description"].strip()
    link = item["link"]
    # Template-based draft only; no external AI model or match-data provider is used.
    story_text = description or "Check the original report for further details."
    script = [
        {"time": "0-10 sec | HOOK", "text": f"Football update: {title}"},
        {"time": "10-20 sec | STORY", "text": story_text[:420]},
        {"time": "20-30 sec | CLOSE",
         "text": "Follow for more football updates. Check the source for the full report."},
    ]
    caption = f"⚽ Football Update\n\n{title}"
    if link:
        caption += f"\n\nRead the original report: {link}"
    hashtags = ["#Football", "#FootballNews", "#Soccer", "#MatchUpdate"]
    lower = title.lower()
    for club, tag in (
        ("arsenal", "#Arsenal"), ("chelsea", "#Chelsea"),
        ("liverpool", "#Liverpool"), ("manchester city", "#ManCity"),
        ("manchester united", "#ManUnited"), ("barcelona", "#Barcelona"),
        ("real madrid", "#RealMadrid"), ("bayern", "#Bayern"),
        ("psg", "#PSG"), ("inter", "#Inter"),
    ):
        if club in lower and tag not in hashtags:
            hashtags.append(tag)
    return {
        "source": item["source"], "title": title, "source_url": link,
        "published": item["published"],
        "video_format": "vertical 9:16 short; suggested duration 30 seconds",
        "script_segments": script, "caption": caption, "hashtags": hashtags,
        "verification_note": (
            "Draft generated from RSS headline/description. Verify teams, score, "
            "scorers, dates and match facts against the linked source before publishing. "
            "No match facts are invented."
        ),
    }

def write_reports(items, failures):
    os.makedirs("output", exist_ok=True)
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d_%H-%M-UTC")
    report_md = f"output/football-report-{stamp}.md"
    report_json = f"output/football-report-{stamp}.json"
    pack_md = f"output/content-pack-{stamp}.md"
    pack_json = f"output/content-pack-{stamp}.json"
    packs = [make_content_pack(item) for item in items]

    with open(report_md, "w", encoding="utf-8") as file:
        file.write("# Football News Briefing\n\n")
        file.write(f"Generated: {now.isoformat()}\n\nStories collected: {len(items)}\n\n")
        if not items:
            file.write("No matching football stories were returned by the feeds.\n\n")
        for index, item in enumerate(items, 1):
            file.write(f"## {index}. {item['title']}\n\n")
            file.write(f"**Source:** {item['source']}  \n")
            file.write(f"**Published:** {item['published'] or 'Not supplied'}\n\n")
            if item["description"]:
                file.write(item["description"] + "\n\n")
            if item["link"]:
                file.write(f"[Read original report]({item['link']})\n\n")
            file.write("---\n\n")
        if failures:
            file.write("## Feed warnings\n\n")
            for failure in failures:
                file.write(f"- {failure}\n")

    with open(report_json, "w", encoding="utf-8") as file:
        json.dump({
            "generated_at": now.isoformat(), "count": len(items),
            "feed_warnings": failures, "stories": items,
        }, file, ensure_ascii=False, indent=2)

    with open(pack_md, "w", encoding="utf-8") as file:
        file.write("# Football Shorts Content Pack\n\n")
        file.write(f"Generated: {now.isoformat()}\n\n")
        file.write("> Template-generated drafts, not AI-verified match analysis. Fact-check before publishing.\n\n")
        for index, pack in enumerate(packs, 1):
            file.write(f"## {index}. {pack['title']}\n\n")
            file.write(f"**Source:** {pack['source']}  \n")
            file.write(f"**Link:** {pack['source_url'] or 'Not supplied'}\n\n")
            file.write("### 30-second video script\n\n")
            for segment in pack["script_segments"]:
                file.write(f"- **{segment['time']}:** {segment['text']}\n")
            file.write("\n### Social caption\n\n")
            file.write(pack["caption"] + "\n\n")
            file.write(" ".join(pack["hashtags"]) + "\n\n")
            file.write(f"**Check before publishing:** {pack['verification_note']}\n\n---\n\n")

    with open(pack_json, "w", encoding="utf-8") as file:
        json.dump({
            "generated_at": now.isoformat(), "count": len(packs),
            "content_packs": packs,
        }, file, ensure_ascii=False, indent=2)

    print(f"Football stories collected: {len(items)}")
    print(f"Generated: {report_md}, {report_json}, {pack_md}, {pack_json}")
    print(f"Feed failures: {len(failures)}")

def main():
    print("Starting zero-cost football news and content-pack automation...")
    stories, failures = collect_news()
    write_reports(stories, failures)
    if not stories:
        print("No stories collected. Check feed availability in the workflow log.")

if __name__ == "__main__":
    main()
