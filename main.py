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
HEADERS = {"User-Agent": "AI-Football-Automation/3.0 (+https://github.com/joyelgamlath12-hash/ai-football-automation)"}
KEYWORDS = (
    "premier league", "la liga", "champions league", "europa league",
    "conference league", "bundesliga", "serie a", "ligue 1", "world cup",
    "football", "soccer", "transfer", "goal", "manager", "uefa", "fifa",
    "arsenal", "chelsea", "liverpool", "manchester", "barcelona",
    "real madrid", "bayern", "psg", "inter", "milan", "newcastle",
)
PREVIEW_TERMS = ("preview", "prediction", "predicts", "predictions", "team news",
                 "build-up", "build up", "fixture", "could", "will face")
RESULT_TERMS = (" beat ", " beats ", " defeated ", " defeat ", " draw ",
                " drew ", " win ", " wins ", " won ", " equaliser",
                " equalizer", " thrash", " comeback", " comeback win")
SCORE_RE = re.compile(r"(?<!\d)(\d{1,2})\s*[-–:]\s*(\d{1,2})(?!\d)")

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

def classify_story(title, description):
    content = f" {title} {description} ".lower()
    score_match = SCORE_RE.search(title) or SCORE_RE.search(description)
    has_result_language = any(term in content for term in RESULT_TERMS)
    is_preview = any(term in content for term in PREVIEW_TERMS)
    if score_match or (has_result_language and not is_preview):
        return "match_result"
    if is_preview:
        return "preview_prediction"
    return "football_news_analysis"

def extract_score(title, description):
    match = SCORE_RE.search(title) or SCORE_RE.search(description)
    if not match:
        return None
    return {"home_or_first_score": int(match.group(1)),
            "away_or_second_score": int(match.group(2)),
            "raw": match.group(0)}

def collect_news():
    session = requests.Session()
    session.headers.update(HEADERS)
    collected, failures = [], []
    for source, url in FEEDS.items():
        try:
            response = session.get(url, timeout=25)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            for item in root.findall(".//item")[:30]:
                title = clean_html(item.findtext("title", "Untitled"))
                link = (item.findtext("link", "") or "").strip()
                description = clean_html(item.findtext("description", ""))
                published = parse_date(item.findtext("pubDate", ""))
                if title and is_football_story(title, description):
                    category = classify_story(title, description)
                    collected.append({
                        "source": source, "title": title,
                        "description": description, "link": link,
                        "published": published, "category": category,
                        "score_detected": extract_score(title, description),
                    })
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            failures.append(f"{source}: {exc}")
            print(f"Feed warning - {source}: {exc}")
    unique = {}
    for item in collected:
        unique[item["link"] or item["title"].lower()] = item
    return list(unique.values()), failures

def build_match_summary(item):
    title = item["title"]
    description = item["description"]
    score = item["score_detected"]
    if item["category"] == "match_result":
        status = "Match-result story"
        if score:
            result_line = f"Score pattern detected in source text: {score['raw']}."
        else:
            result_line = "The source describes a match result, but no score was detected."
        summary = description or title
    elif item["category"] == "preview_prediction":
        status = "Preview or prediction"
        result_line = "No completed-match result is asserted by this automation."
        summary = description or title
    else:
        status = "General football news or analysis"
        result_line = "No completed-match score was confidently detected."
        summary = description or title
    return {
        "status": status,
        "summary_from_source": summary,
        "score_detected": score,
        "result_note": result_line,
        "analysis_limit": (
            "This is rule-based classification of RSS text, not tactical analysis. "
            "Team order and score meaning are not inferred from a score pattern."
        ),
    }

def make_content_pack(item):
    title = item["title"].strip()
    description = item["description"].strip()
    link = item["link"]
    match_summary = build_match_summary(item)
    body = description or "Check the original report for confirmed details."
    if item["category"] == "match_result":
        hook = f"Full-time football update: {title}"
        middle = f"What the source reports: {body[:420]}"
        close = "Follow for more verified football updates. Check the source for full match details."
    elif item["category"] == "preview_prediction":
        hook = f"Match preview: {title}"
        middle = body[:420]
        close = "This is a preview, not a final result. Follow for more football updates."
    else:
        hook = f"Football news: {title}"
        middle = body[:420]
        close = "Follow for more football news and analysis."
    script = [
        {"time": "0-10 sec | HOOK", "text": hook},
        {"time": "10-20 sec | MAIN STORY", "text": middle},
        {"time": "20-30 sec | CLOSE", "text": close},
    ]
    caption = f"⚽ {match_summary['status']}\n\n{title}"
    if link:
        caption += f"\n\nSource: {link}"
    hashtags = ["#Football", "#FootballNews", "#Soccer"]
    lower = title.lower()
    for club, tag in (
        ("arsenal", "#Arsenal"), ("chelsea", "#Chelsea"),
        ("liverpool", "#Liverpool"), ("manchester city", "#ManCity"),
        ("manchester united", "#ManUnited"), ("barcelona", "#Barcelona"),
        ("real madrid", "#RealMadrid"), ("bayern", "#Bayern"),
        ("psg", "#PSG"), ("inter", "#Inter"), ("newcastle", "#Newcastle"),
        ("tottenham", "#Tottenham"), ("leeds", "#LeedsUnited"),
    ):
        if club in lower and tag not in hashtags:
            hashtags.append(tag)
    return {
        "source": item["source"], "title": title, "source_url": link,
        "published": item["published"], "category": item["category"],
        "match_summary": match_summary,
        "video_format": "vertical 9:16 short; suggested duration 30 seconds",
        "script_segments": script, "caption": caption, "hashtags": hashtags,
        "verification_note": (
            "Verify the teams, score, scorers, date and match facts against the linked "
            "original source before publishing. RSS text may be incomplete. "
            "No missing score or scorer is invented."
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
    counts = {
        "match_result": sum(x["category"] == "match_result" for x in items),
        "preview_prediction": sum(x["category"] == "preview_prediction" for x in items),
        "football_news_analysis": sum(x["category"] == "football_news_analysis" for x in items),
    }

    with open(report_md, "w", encoding="utf-8") as file:
        file.write("# AI Football News Report — Version 3\n\n")
        file.write(f"Generated: {now.isoformat()}\n\n")
        file.write(f"Stories collected: **{len(items)}**\n\n")
        file.write("## Category summary\n\n")
        for key, count in counts.items():
            file.write(f"- {key.replace('_', ' ').title()}: {count}\n")
        file.write("\n> Categories are detected from RSS text using rules. They are not independently verified.\n\n")
        for index, item in enumerate(items, 1):
            file.write(f"## {index}. {item['title']}\n\n")
            file.write(f"**Source:** {item['source']}  \n")
            file.write(f"**Category:** {item['category'].replace('_', ' ').title()}  \n")
            file.write(f"**Published:** {item['published'] or 'Not supplied'}\n\n")
            if item["description"]:
                file.write(item["description"] + "\n\n")
            if item["score_detected"]:
                file.write(f"**Score pattern found:** `{item['score_detected']['raw']}` (team order not inferred)\n\n")
            if item["link"]:
                file.write(f"[Read original report]({item['link']})\n\n")
            file.write("---\n\n")
        if failures:
            file.write("## Feed warnings\n\n")
            for failure in failures:
                file.write(f"- {failure}\n")

    with open(report_json, "w", encoding="utf-8") as file:
        json.dump({
            "version": 3, "generated_at": now.isoformat(), "count": len(items),
            "category_counts": counts, "feed_warnings": failures, "stories": items,
        }, file, ensure_ascii=False, indent=2)

    with open(pack_md, "w", encoding="utf-8") as file:
        file.write("# Football Shorts Content Pack — Version 3\n\n")
        file.write(f"Generated: {now.isoformat()}\n\n")
        file.write("> Rule-based drafts from RSS text. This is not LLM-generated tactical analysis. Fact-check before publishing.\n\n")
        for index, pack in enumerate(packs, 1):
            file.write(f"## {index}. {pack['title']}\n\n")
            file.write(f"**Type:** {pack['category'].replace('_', ' ').title()}  \n")
            file.write(f"**Source:** {pack['source']}  \n")
            file.write(f"**Link:** {pack['source_url'] or 'Not supplied'}\n\n")
            file.write("### Match summary\n\n")
            file.write(f"- {pack['match_summary']['status']}\n")
            file.write(f"- {pack['match_summary']['result_note']}\n")
            file.write(f"- {pack['match_summary']['summary_from_source']}\n\n")
            file.write("### 30-second video script\n\n")
            for segment in pack["script_segments"]:
                file.write(f"- **{segment['time']}:** {segment['text']}\n")
            file.write("\n### Social caption\n\n")
            file.write(pack["caption"] + "\n\n")
            file.write(" ".join(pack["hashtags"]) + "\n\n")
            file.write(f"**Check before publishing:** {pack['verification_note']}\n\n---\n\n")

    with open(pack_json, "w", encoding="utf-8") as file:
        json.dump({
            "version": 3, "generated_at": now.isoformat(), "count": len(packs),
            "content_packs": packs,
        }, file, ensure_ascii=False, indent=2)

    print(f"Football stories collected: {len(items)}")
    print("Category counts: " + json.dumps(counts))
    print(f"Generated: {report_md}, {report_json}, {pack_md}, {pack_json}")
    print(f"Feed failures: {len(failures)}")

def main():
    print("Starting zero-cost AI Football Automation V3...")
    stories, failures = collect_news()
    write_reports(stories, failures)
    if not stories:
        print("No stories collected. Check feed availability in the workflow log.")

if __name__ == "__main__":
    main()
