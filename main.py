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

HEADERS = {"User-Agent": "AI-Football-Automation/1.0"}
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
    text = (title + " " + description).lower()
    return any(word in text for word in KEYWORDS)

def collect_news():
    session = requests.Session()
    session.headers.update(HEADERS)
    collected, failures = [], []

    for source, url in FEEDS.items():
        try:
            response = session.get(url, timeout=25)
            response.raise_for_status()
            root = ET.fromstring(response.content)

            for item in root.findall(".//item"):
                title = clean_html(item.findtext("title", "Untitled"))
                link = (item.findtext("link", "") or "").strip()
                description = clean_html(item.findtext("description", ""))
                published = parse_date(item.findtext("pubDate", ""))

                if title and is_football_story(title, description):
                    collected.append({
                        "source": source,
                        "title": title,
                        "description": description,
                        "link": link,
                        "published": published,
                    })
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            failures.append(f"{source}: {exc}")
            print(f"Feed warning - {source}: {exc}")

    unique = {}
    for item in collected:
        unique[item["link"] or item["title"].lower()] = item
    return list(unique.values()), failures

def write_reports(items, failures):
    os.makedirs("output", exist_ok=True)
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d_%H-%M-UTC")
    markdown_path = f"output/football-report-{stamp}.md"
    json_path = f"output/football-report-{stamp}.json"

    with open(markdown_path, "w", encoding="utf-8") as file:
        file.write("# Football News Briefing\n\n")
        file.write(f"Generated: {now.isoformat()}\n\n")
        file.write(f"Stories collected: {len(items)}\n\n")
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

    with open(json_path, "w", encoding="utf-8") as file:
        json.dump({
            "generated_at": now.isoformat(),
            "count": len(items),
            "feed_warnings": failures,
            "stories": items,
        }, file, ensure_ascii=False, indent=2)

    print(f"Football stories collected: {len(items)}")
    print(f"Markdown report: {markdown_path}")
    print(f"JSON report: {json_path}")

def main():
    print("Starting zero-cost football news automation...")
    stories, failures = collect_news()
    write_reports(stories, failures)
    if not stories:
        print("No stories collected. Check feed availability in the workflow log.")

if __name__ == "__main__":
    main()
