import json
import os
import re
from difflib import SequenceMatcher
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit

import requests

VERSION = "4.5"
TOP_CONTENT_PACKS = 10
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports Football": "https://www.skysports.com/rss/12040",
}
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; AIFootballAutomation/4.5)"}

FOOTBALL_SIGNALS = (
    "football", "soccer", "premier league", "champions league", "europa league",
    "conference league", "la liga", "bundesliga", "serie a", "ligue 1",
    "fa cup", "carabao cup", "efl cup", "world cup", "women's super league",
    "uefa", "fifa", "afcon", "copa america", "mls", "world cup qualifiers",
)
CLUB_SIGNALS = (
    "arsenal", "chelsea", "liverpool", "manchester united", "manchester city",
    "tottenham", "newcastle united", "aston villa", "villa", "everton", "west ham",
    "brighton", "crystal palace", "nottingham forest", "fulham", "brentford",
    "leeds united", "sunderland", "barcelona", "real madrid", "atletico madrid",
    "athletic club", "bayern munich", "borussia dortmund", "bayer leverkusen",
    "paris saint-germain", "psg", "inter milan", "ac milan", "juventus",
    "napoli", "roma", "ajax", "celtic", "rangers", "benfica", "porto",
    "sporting cp", "al-nassr", "al hilal", "inter miami",
)
# Common short names and aliases mapped to one canonical club name.
CLUB_ALIASES = {
    "arsenal": ("arsenal", "the gunners"),
    "chelsea": ("chelsea",),
    "liverpool": ("liverpool",),
    "manchester united": ("manchester united", "man utd", "man united", "united"),
    "manchester city": ("manchester city", "man city", "man. city", "city"),
    "tottenham": ("tottenham", "spurs"),
    "newcastle united": ("newcastle united", "newcastle"),
    "aston villa": ("aston villa", "villa"),
    "everton": ("everton",),
    "west ham": ("west ham", "west ham united"),
    "brighton": ("brighton", "brighton and hove albion"),
    "crystal palace": ("crystal palace", "palace"),
    "nottingham forest": ("nottingham forest", "nottm forest", "forest"),
    "fulham": ("fulham",), "brentford": ("brentford",),
    "leeds united": ("leeds united", "leeds"), "sunderland": ("sunderland",),
    "barcelona": ("barcelona", "barca"), "real madrid": ("real madrid",),
    "atletico madrid": ("atletico madrid", "atletico"),
    "athletic club": ("athletic club", "athletic bilbao"),
    "bayern munich": ("bayern munich", "bayern"),
    "borussia dortmund": ("borussia dortmund", "dortmund"),
    "bayer leverkusen": ("bayer leverkusen", "leverkusen"),
    "paris saint-germain": ("paris saint-germain", "psg"),
    "inter milan": ("inter milan", "inter"), "ac milan": ("ac milan",),
    "juventus": ("juventus", "juve"), "napoli": ("napoli",),
    "roma": ("roma", "as roma"), "ajax": ("ajax",), "celtic": ("celtic",),
    "rangers": ("rangers",), "benfica": ("benfica",), "porto": ("porto",),
    "sporting cp": ("sporting cp", "sporting lisbon"),
    "al-nassr": ("al-nassr", "al nassr"), "al hilal": ("al hilal", "al-hilal"),
    "inter miami": ("inter miami",), "ipswich town": ("ipswich", "ipswich town"),
    "charlton athletic": ("charlton", "charlton athletic"),
    "wolverhampton wanderers": ("wolves", "wolverhampton", "wolverhampton wanderers"),
}
NON_FOOTBALL_TERMS = (
    "darts", "pdc world", "premier league darts", "cricket", "ipl ",
    "indian premier league", "test match", "t20", "one-day international",
    "rugby", "six nations", "formula 1", "f1 grand prix", "motogp",
    "tennis", "wimbledon", "atp tour", "wta tour", "snooker", "boxing",
    "ufc", "mma", "nba", "nfl", "super bowl", "golf", "pga tour",
    "olympics", "badminton", "gardening", "choir", "walking group",
)
LOW_VALUE_HEADLINE_TERMS = (
    "football daily", "football weekly", "women's football weekly",
    "podcast", "radio 5 live", "team of the week",
)
PREVIEW_TERMS = (
    "preview", "prediction", "predicts", "predictions", "team news",
    "build-up", "build up", "kick-off", "kickoff", "will face", "set to face",
    "fixture", "fixtures", "schedule", "upcoming match",
)
SCORE_RE = re.compile(r"(?<!\d)(\d{1,2})\s*[-–:]\s*(\d{1,2})(?!\d)")
# Keep only strong outcome verbs. Generic "win"/"defeat" wording can appear
# in interviews and opinion headlines and is not sufficient on its own.
RESULT_PATTERNS = (
    re.compile(r"\b(?:beat|beats|defeated|thrashed|edged|overcame)\b", re.I),
    re.compile(r"\b(?:draw|drew|defeat|defeats|lost)\b", re.I),
)

def clean_text(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    value = re.sub(r"&nbsp;|&#160;", " ", value, flags=re.I)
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
    title_text = f" {title.lower()} "
    full_text = f" {title} {description} ".lower()
    if any(term in full_text for term in NON_FOOTBALL_TERMS):
        return False
    if any(term in title_text for term in LOW_VALUE_HEADLINE_TERMS):
        return False
    alias_terms = (alias for aliases in CLUB_ALIASES.values() for alias in aliases)
    return (
        any(term in title_text for term in FOOTBALL_SIGNALS)
        or any(term in title_text for term in CLUB_SIGNALS)
        or any(re.search(r"(?<![a-z])" + re.escape(alias) + r"(?![a-z])", title.lower())
               for alias in alias_terms)
    )

def find_mentioned_teams(title):
    """Return canonical club names found in a headline, avoiding alias double-counts."""
    found = set()
    lower = title.lower()
    for canonical, aliases in CLUB_ALIASES.items():
        for alias in aliases:
            if re.search(r"(?<![a-z])" + re.escape(alias) + r"(?![a-z])", lower):
                found.add(canonical)
                break
    # Keep older club signals that are not yet in the alias map.
    for club in CLUB_SIGNALS:
        if club not in CLUB_ALIASES and re.search(r"(?<![a-z])" + re.escape(club) + r"(?![a-z])", lower):
            found.add(club)
    return found


def event_key(item):
    """A conservative match key: only use it when two distinct clubs are named."""
    teams = find_mentioned_teams(item.get("title", ""))
    if len(teams) >= 2:
        return "match:" + "|".join(sorted(teams))
    return ""


def classify_story(title, description):
    title_text = f" {title.lower()} "

    if any(term in title_text for term in PREVIEW_TERMS):
        return "preview_prediction"

    interview_markers = (
        " says ", " praises ", " questions ", " admits ", " insists ",
        " reacts ", " believes ", " reveals ", " tells ",
        " claims ", " feels ", " felt ",
    )
    quoted_or_interview = (
        title.lstrip().startswith(("'", '"', "“", "‘"))
        or any(marker in title_text for marker in interview_markers)
    )
    if quoted_or_interview:
        return "football_news_analysis"

    if SCORE_RE.search(title):
        return "match_result"

    mentioned_teams = find_mentioned_teams(title)
    result_context = (
        r"\b(?:nets?|scores?)\s+(?:twice|two|three|\d+)\b",
        r"\b(?:put|puts)\s+\w+\s+past\b",
        r"\b(?:earn|earns)\s+(?:a\s+)?win\b",
        r"\b(?:sweep|sweeps|swept)\s+past\b",
        r"\b(?:dismantle|dismantles|thrashed|thrash|thrashes)\b",
        r"\b(?:squander|squanders|squandered)\b.*\b(?:point|points|draw|lead)\b",
        r"\b(?:edge|edges|edged)\b.*\b(?:contest|win|victory|past)\b",
        r"\b(?:withstand|withstands|withstood)\b.*\b(?:earn|earned|get|gets)\b",
        r"\b(?:leave|leaves|left) it late\b.*\b(?:win|point|draw)\b",
    )
    explicit_result = any(re.search(pattern, title, re.I) for pattern in result_context)
    strong_result = any(pattern.search(title) for pattern in RESULT_PATTERNS)

    if len(mentioned_teams) >= 2 and (strong_result or explicit_result):
        return "match_result"
    if len(mentioned_teams) >= 1 and explicit_result:
        return "match_result"
    return "football_news_analysis"

def extract_score(title, description):
    match = SCORE_RE.search(title)
    if not match:
        return None
    return {
        "first_number": int(match.group(1)),
        "second_number": int(match.group(2)),
        "raw": match.group(0),
        "warning": "Headline score pattern only; team order and home/away meaning are not inferred.",
    }

def normalize_link(link):
    link = (link or "").strip()
    if not link:
        return ""
    parts = urlsplit(link)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), parts.query, ""))

def title_key(title):
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()

def token_similarity(a, b):
    ta, tb = set(title_key(a).split()), set(title_key(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)

def collect_news():
    session = requests.Session()
    session.headers.update(HEADERS)
    collected, feed_status = [], []
    for source, url in FEEDS.items():
        status = {"source": source, "url": url, "status": "ok",
                  "items_seen": 0, "football_items": 0, "ignored_items": 0,
                  "error": ""}
        try:
            response = session.get(url, timeout=20)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            items = root.findall(".//item")
            if not items:
                status["status"] = "empty"
            for item in items[:50]:
                status["items_seen"] += 1
                title = clean_text(item.findtext("title", ""))
                description = clean_text(item.findtext("description", ""))
                link = normalize_link(item.findtext("link", ""))
                published = parse_date(item.findtext("pubDate", ""))
                if not title or not is_football_story(title, description):
                    status["ignored_items"] += 1
                    continue
                status["football_items"] += 1
                collected.append({
                    "source": source, "title": title, "description": description,
                    "link": link, "published": published,
                    "category": classify_story(title, description),
                    "score_detected": extract_score(title, description),
                })
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            status["status"] = "error"
            status["error"] = f"{type(exc).__name__}: {exc}"
            print(f"Feed warning - {source}: {status['error']}")
        feed_status.append(status)

    # Deduplicate exact links, similar headlines, and repeated result reports
    # for the same two named clubs. News angles about one club are retained.
    unique, seen_links = [], set()
    for item in collected:
        link = item["link"]
        if link and link in seen_links:
            continue
        if link:
            seen_links.add(link)
        duplicate = False
        current_event = event_key(item) if item["category"] == "match_result" else ""
        for old in unique:
            similar_title = (
                token_similarity(item["title"], old["title"]) >= 0.55
                or SequenceMatcher(None, title_key(item["title"]), title_key(old["title"])).ratio() >= 0.62
            )
            same_result_event = (
                current_event and old["category"] == "match_result"
                and event_key(old) == current_event
            )
            if similar_title or same_result_event:
                duplicate = True
                break
        if not duplicate:
            unique.append(item)
    return unique, feed_status

def date_sort_key(item):
    try:
        return datetime.fromisoformat(item.get("published", "").replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError, OverflowError):
        return 0

def select_top_stories(items, limit=TOP_CONTENT_PACKS):
    # Newest RSS items first, with a maximum of two packs per named match.
    eligible = [x for x in items if not any(t in x["title"].lower() for t in LOW_VALUE_HEADLINE_TERMS)]
    ordered = sorted(eligible, key=date_sort_key, reverse=True)
    selected, event_counts = [], {}
    for item in ordered:
        key = event_key(item) if item["category"] == "match_result" else ""
        if key and event_counts.get(key, 0) >= 2:
            continue
        selected.append(item)
        if key:
            event_counts[key] = event_counts.get(key, 0) + 1
        if len(selected) >= limit:
            break
    return selected

def build_content_pack(item):
    title = item["title"]
    body = item["description"] or "Check the original report for confirmed details."
    category = item["category"]
    if category == "match_result":
        hook = f"Match result update: {title}"
        close = "Check the original source for complete match details. Follow for more football updates."
    elif category == "preview_prediction":
        hook = f"Upcoming match preview: {title}"
        close = "This is a preview, not a final result. Follow for more football updates."
    else:
        hook = f"Football news update: {title}"
        close = "Follow for more football news and updates."
    return {
        "source": item["source"], "title": title, "source_url": item["link"],
        "published": item["published"], "category": category,
        "score_detected": item["score_detected"],
        "video_format": "Vertical 9:16 short, suggested duration 30 seconds",
        "script_segments": [
            {"time": "0-10 sec", "text": hook},
            {"time": "10-20 sec", "text": body[:450]},
            {"time": "20-30 sec", "text": close},
        ],
        "caption": f"⚽ {title}" + (f"\n\nSource: {item['link']}" if item["link"] else ""),
        "hashtags": ["#Football", "#FootballNews", "#Soccer", "#Shorts"],
        "verification_note": (
            "Verify teams, score, scorers, date and match facts against the original "
            "source before publishing. No missing score or scorer is invented."
        ),
    }

def write_reports(items, feed_status):
    os.makedirs("output", exist_ok=True)
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d_%H-%M-UTC")
    counts = {
        "match_result": sum(x["category"] == "match_result" for x in items),
        "preview_prediction": sum(x["category"] == "preview_prediction" for x in items),
        "football_news_analysis": sum(x["category"] == "football_news_analysis" for x in items),
    }
    selected = select_top_stories(items)
    packs = [build_content_pack(item) for item in selected]
    report_md = f"output/football-report-v{VERSION}-{stamp}.md"
    report_json = f"output/football-report-v{VERSION}-{stamp}.json"
    pack_md = f"output/content-pack-v{VERSION}-{stamp}.md"
    pack_json = f"output/content-pack-v{VERSION}-{stamp}.json"

    with open(report_md, "w", encoding="utf-8") as f:
        f.write(f"# AI Football News Report — Version {VERSION}\n\n")
        f.write(f"Generated: {now.isoformat()}\n\n")
        f.write(f"Football stories collected: **{len(items)}**\n\n")
        f.write("## Category summary\n\n")
        for name, count in counts.items():
            f.write(f"- {name.replace('_', ' ').title()}: {count}\n")
        f.write("\n> Classification is headline-led and rule-based. Review before publishing.\n\n")
        f.write("## Feed health\n\n")
        for feed in feed_status:
            f.write(f"- **{feed['source']}**: {feed['status']}; "
                    f"seen {feed['items_seen']}, football {feed['football_items']}, "
                    f"ignored {feed['ignored_items']}")
            if feed["error"]:
                f.write(f"; error: {feed['error']}")
            f.write("\n")
        f.write("\n## Stories\n\n")
        for i, item in enumerate(items, 1):
            f.write(f"### {i}. {item['title']}\n\n")
            f.write(f"- Source: {item['source']}\n")
            f.write(f"- Category: {item['category']}\n")
            f.write(f"- Published: {item['published'] or 'Not supplied'}\n")
            if item["score_detected"]:
                f.write(f"- Headline score pattern: `{item['score_detected']['raw']}` (team order not inferred)\n")
            if item["description"]:
                f.write(f"\n{item['description']}\n")
            if item["link"]:
                f.write(f"\n[Open original report]({item['link']})\n")
            f.write("\n---\n\n")

    with open(report_json, "w", encoding="utf-8") as f:
        json.dump({
            "version": VERSION, "generated_at": now.isoformat(),
            "story_count": len(items), "category_counts": counts,
            "feed_status": feed_status, "stories": items,
        }, f, ensure_ascii=False, indent=2)

    with open(pack_md, "w", encoding="utf-8") as f:
        f.write(f"# Football Shorts Content Pack — Version {VERSION}\n\n")
        f.write(f"Selected **{len(packs)}** newest eligible stories from {len(items)} collected football stories.\n\n")
        f.write("> Selection is based on RSS publication time, not an AI quality ranking. Drafts require fact-checking.\n\n")
        for i, pack in enumerate(packs, 1):
            f.write(f"## {i}. {pack['title']}\n\n")
            f.write(f"**Category:** {pack['category']}  \n")
            f.write(f"**Source:** {pack['source']}  \n")
            f.write(f"**Link:** {pack['source_url'] or 'Not supplied'}\n\n")
            f.write("### 30-second script\n\n")
            for segment in pack["script_segments"]:
                f.write(f"- **{segment['time']}:** {segment['text']}\n")
            f.write("\n### Caption\n\n")
            f.write(pack["caption"] + "\n\n")
            f.write(" ".join(pack["hashtags"]) + "\n\n")
            f.write(f"**Before publishing:** {pack['verification_note']}\n\n---\n\n")

    with open(pack_json, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "generated_at": now.isoformat(),
                   "selected_count": len(packs), "selection_rule": "newest eligible RSS publication time",
                   "content_packs": packs}, f, ensure_ascii=False, indent=2)

    print(f"V{VERSION} football stories collected: {len(items)}")
    print(f"Content packs selected: {len(packs)} (newest eligible first)")
    print("Category counts: " + json.dumps(counts))
    print("Feed status: " + json.dumps(feed_status))
    print("Generated files:")
    for path in (report_md, report_json, pack_md, pack_json):
        print(f" - {path}")

def main():
    print(f"Starting AI Football Automation V{VERSION}...")
    items, feed_status = collect_news()
    write_reports(items, feed_status)
    if not items:
        print("WARNING: No football stories collected. Check feed status above.")

if __name__ == "__main__":
    main()
