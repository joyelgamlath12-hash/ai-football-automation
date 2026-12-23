#!/usr/bin/env python3
"""AI Football Automation V4.7: football RSS filtering, classification and grounded content packs."""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

VERSION = "4.7"
MAX_STORIES, MAX_PACKS, MAX_PER_SOURCE, MAX_PER_MATCH = 10, 10, 6, 2
OUTPUT_DIR = Path("output")
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports": "https://www.skysports.com/rss/12040",
}

# Keep aliases specific. Short aliases such as "Villa", "Palace" and "Roma"
# are checked with word boundaries and are only one signal among several.
ALIASES = {
    "Arsenal": ["arsenal"], "Aston Villa": ["aston villa", "villa"],
    "Bournemouth": ["bournemouth"], "Brentford": ["brentford"],
    "Brighton": ["brighton"], "Burnley": ["burnley"], "Chelsea": ["chelsea"],
    "Crystal Palace": ["crystal palace", "palace"], "Everton": ["everton"],
    "Fulham": ["fulham"], "Leeds United": ["leeds united"],
    "Liverpool": ["liverpool"], "Manchester City": ["manchester city", "man city"],
    "Manchester United": ["manchester united", "man utd", "man united"],
    "Newcastle United": ["newcastle united"], "Nottingham Forest": ["nottingham forest", "nottm forest"],
    "Sunderland": ["sunderland"], "Tottenham": ["tottenham", "spurs"],
    "West Ham": ["west ham"], "Wolves": ["wolverhampton", "wolves"],
    "Barcelona": ["barcelona", "barca"], "Real Madrid": ["real madrid"],
    "Atletico Madrid": ["atletico madrid"], "Real Betis": ["real betis", "betis"],
    "Sevilla": ["sevilla"], "Bayern Munich": ["bayern munich", "bayern"],
    "Borussia Dortmund": ["borussia dortmund", "dortmund"],
    "Bayer Leverkusen": ["bayer leverkusen", "leverkusen"],
    "RB Leipzig": ["rb leipzig"], "AC Milan": ["ac milan"],
    "Juventus": ["juventus"], "Napoli": ["napoli"], "Roma": ["as roma"],
    "Paris Saint-Germain": ["paris saint-germain", "psg"],
    "Celtic": ["celtic"], "Rangers": ["rangers"],
}

FOOTBALL_SIGNALS = (
    "football", "soccer", "premier league", "champions league", "europa league",
    "conference league", "fa cup", "carabao cup", "la liga", "serie a",
    "bundesliga", "ligue 1", "world cup", "copa america", "afcon", "fifa",
    "uefa", "goalkeeper", "striker", "midfielder", "defender", "hat trick",
    "penalty shootout", "red card", "yellow card", "offside", "clean sheet",
    "premierleague", "women's super league", "wsl", "under-21", "u21",
)
NON_FOOTBALL_SIGNALS = (
    "world darts", "darts championship", "pdc", "darts", "snooker",
    "formula 1", "f1", "rugby", "cricket", "tennis", "golf", "boxing",
    "nba", "basketball", "ice hockey",
)
PREVIEW = (
    "preview", "predictions", "prediction", "team news", "predicted line-up",
    "predicted lineup", "match preview", "fixture preview", "who will win",
    "pre-match", "before the match", "starting xi",
)
RESULT_WORDS = (
    " beat ", " beats ", " beaten ", " defeat ", " defeats ", " defeated ",
    " win ", " wins ", " won ", " draw ", " draws ", " drew ", " lose ",
    " loses ", " lost ", " thrash ", " thrashed ", " held ", " edge ",
    " edges ", " survive ", " survives ", " crush ", " crushed ", " stun ",
    " stuns ", " stunned ", " see off ", " saw off ", " knock out ",
    " knocked out ", " eliminate ", " eliminated ", " crash out ",
    " crashes out ", " advance ", " advances ", " progress ", " progresses ",
    " held to a draw ",
)
INTERVIEW_RE = re.compile(
    r"\b(?:says|said|tells|told|admits|admitted|reveals|revealed|insists|"
    r"believes|warns|praises|backs|questions|responds|speaks|claims)\b",
    re.I,
)
TRANSFER = (
    "transfer", "signing", "signs for", "signed for", "joins", "joined",
    "deal agreed", "bid", "loan move", "contract extension", "contract talks",
    "transfer target", "interest in", "agrees deal", "agree deal",
)

def clean(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", value or "")).strip()

def norm(value: str) -> str:
    value = clean(value).lower()
    value = re.sub(r"https?://\S+", " ", value)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", value)).strip()

def date_ts(value: str) -> float:
    try:
        dt = parsedate_to_datetime(value)
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except Exception:
        return 0.0

def fetch(source: str, url: str) -> list[dict[str, Any]]:
    try:
        request = Request(url, headers={"User-Agent": f"AI-Football-Automation/{VERSION}"})
        with urlopen(request, timeout=20) as response:
            root = ET.fromstring(response.read())
    except Exception as exc:
        print(f"[WARN] {source} feed unavailable: {exc}")
        return []
    stories = []
    for item in root.findall(".//item"):
        title = clean(item.findtext("title", ""))
        link = clean(item.findtext("link", ""))
        description = clean(item.findtext("description", ""))
        published = clean(item.findtext("pubDate", ""))
        if title and link:
            stories.append({
                "source": source, "title": title, "link": link,
                "description": description, "pub_date": published,
                "published_ts": date_ts(published),
            })
    return stories

def teams_in(value: str) -> list[str]:
    found = []
    lowered = value.lower()
    for club, aliases in ALIASES.items():
        if any(re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", lowered)
               for alias in aliases):
            found.append(club)
    return found

def is_football(story: dict[str, Any]) -> bool:
    title = norm(story.get("title", ""))
    description = norm(story.get("description", ""))
    combined = f"{title} {description}"
    # Explicit non-football sports are rejected unless the headline/description
    # also contains a clear football competition or football-specific term.
    has_clear_football = any(term in combined for term in FOOTBALL_SIGNALS)
    has_club = bool(teams_in(title))
    if any(term in combined for term in NON_FOOTBALL_SIGNALS) and not has_clear_football:
        return False
    return has_clear_football or has_club

def classify(story: dict[str, Any]) -> str:
    title = clean(story.get("title", ""))
    title_norm = norm(title)
    combined = norm(title + " " + story.get("description", ""))
    padded = f" {title_norm} "

    if any(term in combined for term in PREVIEW):
        return "preview_prediction"

    if any(term in combined for term in TRANSFER):
        return "transfer_news"

    # Only classify as an interview/quote when the title contains a clear
    # attribution verb. This check precedes generic result wording so that
    # "Alonso on Chelsea defeat" remains analysis, not a match report.
    if INTERVIEW_RE.search(title):
        return "football_news_analysis"

    teams = teams_in(title)
    has_score = bool(re.search(r"\b\d{1,2}\s*[-–:]\s*\d{1,2}\b", title))
    result_language = any(term in padded for term in RESULT_WORDS)
    result_language = result_language or bool(re.search(r"\bput\s+\w+\s+past\b", title_norm))
    result_language = result_language or bool(re.search(r"\b(?:win|wins|won|beat|beats|defeat|defeated)\b", title_norm))

    if (len(teams) >= 2 or has_score) and result_language:
        return "match_result"

    # Knockout/elimination headlines sometimes name only one recognised club
    # plus its opponent's youth-team shorthand.
    knockout = any(term in padded for term in (
        " knocked out ", " eliminated ", " crash out ", " crashes out ",
        " crashed out ", " advance ", " advances ", " progress ", " progresses ",
    ))
    if knockout and teams and ("u21" in title_norm or "under 21" in title_norm or len(teams) >= 2):
        return "match_result"

    return "football_news_analysis"

def canon(url: str) -> str:
    try:
        parsed = urlsplit(url)
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(),
                           parsed.path.rstrip("/"), "", ""))
    except Exception:
        return url

def similarity(first: dict[str, Any], second: dict[str, Any]) -> float:
    a, b = norm(first.get("title", "")), norm(second.get("title", ""))
    if not a or not b:
        return 0.0
    wa, wb = set(a.split()), set(b.split())
    overlap = len(wa & wb) / max(1, len(wa | wb))
    return max(SequenceMatcher(None, a, b).ratio(), overlap)

def duplicate(first: dict[str, Any], second: dict[str, Any]) -> bool:
    first_url, second_url = canon(first.get("link", "")), canon(second.get("link", ""))
    if first_url and first_url == second_url:
        return True
    score = similarity(first, second)
    if score >= 0.78:
        return True
    shared_teams = set(teams_in(first.get("title", ""))) & set(teams_in(second.get("title", "")))
    shared_words = set(norm(first.get("title", "")).split()) & set(norm(second.get("title", "")).split())
    # Conservative cross-source match: require same club(s), several shared
    # meaningful words and a fairly high similarity score.
    return bool(shared_teams) and len(shared_words) >= 5 and score >= 0.58

def dedupe(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for item in sorted(items, key=lambda story: len(story.get("description", "")), reverse=True):
        if not any(duplicate(item, existing) for existing in kept):
            kept.append(item)
    return kept

def event_key(story: dict[str, Any]) -> str:
    # Event caps apply only to match-result headlines with exactly two teams.
    if classify(story) != "match_result":
        return ""
    found = sorted(teams_in(story.get("title", "")))
    return "|".join(found) if len(found) == 2 else ""

def select(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    eligible = sorted(
        (item for item in items if is_football(item)),
        key=lambda item: item.get("published_ts", 0), reverse=True,
    )
    selected: list[dict[str, Any]] = []
    source_counts: Counter[str] = Counter()
    event_counts: Counter[str] = Counter()

    # First pass respects both source and match caps.
    for item in eligible:
        source = item.get("source", "Unknown")
        event = event_key(item)
        if source_counts[source] >= MAX_PER_SOURCE:
            continue
        if event and event_counts[event] >= MAX_PER_MATCH:
            continue
        selected.append(item)
        source_counts[source] += 1
        if event:
            event_counts[event] += 1
        if len(selected) >= MAX_STORIES:
            return selected

    # Second pass fills remaining slots while still enforcing source limits.
    # The match cap is not relaxed; this prevents a single fixture dominating.
    chosen_urls = {canon(item.get("link", "")) for item in selected}
    for item in eligible:
        url = canon(item.get("link", ""))
        if url in chosen_urls:
            continue
        source = item.get("source", "Unknown")
        event = event_key(item)
        if source_counts[source] >= MAX_PER_SOURCE:
            continue
        if event and event_counts[event] >= MAX_PER_MATCH:
            continue
        selected.append(item)
        chosen_urls.add(url)
        source_counts[source] += 1
        if event:
            event_counts[event] += 1
        if len(selected) >= MAX_STORIES:
            break
    return selected

def split_description(description: str, title: str) -> tuple[str, str]:
    text = clean(description)
    if not text:
        return title, ""
    # Split at sentence boundaries, preserving the source's own wording.
    sentences = re.split(r"(?<=[.!?])\s+", text)
    first = sentences[0].strip()
    remainder = " ".join(sentences[1:]).strip()
    if not remainder and len(first) > 230:
        midpoint = min(len(first) // 2, 230)
        cut = first.rfind(" ", 0, midpoint)
        if cut > 80:
            remainder = first[cut + 1:]
            first = first[:cut]
    return first[:420], remainder[:420]

def content_pack(story: dict[str, Any]) -> dict[str, Any]:
    title = clean(story.get("title", ""))
    description = clean(story.get("description", ""))
    category = classify(story)
    first_detail, second_detail = split_description(description, title)

    if category == "match_result":
        hook = f"Full-time update: {title}"
        closing = ("That is the main result from this report. Follow for more verified "
                   "football updates and match reactions.")
        hashtags = "#Football #MatchResult #FootballNews #FootballShorts"
    elif category == "preview_prediction":
        hook = f"Coming up: {title}"
        closing = ("This is a preview, not a confirmed result. Check the latest team news "
                   "before the match.")
        hashtags = "#Football #MatchPreview #FootballNews #FootballShorts"
    elif category == "transfer_news":
        hook = f"Transfer update: {title}"
        closing = ("The report concerns transfer or contract news. Follow for further "
                   "updates as more information becomes available.")
        hashtags = "#Football #TransferNews #FootballNews #FootballShorts"
    else:
        hook = title
        closing = ("That is the key detail available in this report. Follow for more "
                   "football news and updates.")
        hashtags = "#Football #FootballNews #Soccer #FootballShorts"

    segment_two = first_detail if description else (
        "The available headline is the main confirmed detail in this feed item."
    )
    segment_three = second_detail if second_detail else closing
    return {
        "category": category,
        "title": title,
        "source": story.get("source", ""),
        "source_url": story.get("link", ""),
        "description": description,
        "video_length": "30 seconds",
        "segments": [
            {"time": "0-10 sec", "voiceover": hook[:420]},
            {"time": "10-20 sec", "voiceover": segment_two[:420]},
            {"time": "20-30 sec", "voiceover": segment_three[:420]},
        ],
        "caption": title + "\n\nFollow for more football updates.",
        "hashtags": hashtags,
        "script_note": "Script uses only the feed headline and description; verify details before publishing.",
    }

def write_reports(stories: list[dict[str, Any]], packs: list[dict[str, Any]]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    counts = Counter(pack["category"] for pack in packs)
    report = {
        "version": VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "stories_found": len(stories),
        "content_packs": len(packs),
        "category_counts": dict(counts),
        "source_counts": dict(Counter(item.get("source", "Unknown") for item in stories)),
        "stories": stories,
    }
    report_json = OUTPUT_DIR / f"football-report-v{VERSION}-{stamp}.json"
    report_md = OUTPUT_DIR / f"football-report-v{VERSION}-{stamp}.md"
    packs_json = OUTPUT_DIR / f"content-pack-v{VERSION}-{stamp}.json"
    packs_md = OUTPUT_DIR / f"content-pack-v{VERSION}-{stamp}.md"
    report_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    packs_json.write_text(json.dumps(packs, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"# AI Football News Report (V{VERSION})", "",
        f"Generated UTC: {report['generated_utc']}",
        f"Selected stories: {len(stories)}", f"Content packs: {len(packs)}", "",
        "## Category counts", "",
    ]
    lines.extend(f"- {key}: {value}" for key, value in counts.items())
    lines += ["", "## Selected stories", ""]
    for index, item in enumerate(stories, 1):
        lines += [
            f"### {index}. {item['title']}",
            f"- Source: {item.get('source', 'Unknown')}",
            f"- Category: {classify(item)}",
            f"- Published: {item.get('pub_date', 'Unknown')}",
            f"- Link: {item.get('link', '')}",
            f"- Summary: {item.get('description', '')}", "",
        ]
    report_md.write_text("\n".join(lines), encoding="utf-8")

    lines = [f"# 30-Second Football Content Packs (V{VERSION})", ""]
    for index, pack in enumerate(packs, 1):
        lines += [
            f"## {index}. {pack['title']}", f"- Category: {pack['category']}",
            f"- Source: {pack['source']}", f"- Link: {pack['source_url']}", "",
            "### Voiceover",
        ]
        lines.extend(f"- **{segment['time']}:** {segment['voiceover']}" for segment in pack["segments"])
        lines += ["", f"**Caption:** {pack['caption']}", "",
                  f"**Hashtags:** {pack['hashtags']}", "",
                  f"**Note:** {pack['script_note']}", ""]
    packs_md.write_text("\n".join(lines), encoding="utf-8")
    print("[OK] Reports written:", report_json, report_md, packs_json, packs_md)

def self_test() -> None:
    cases = [
        ("Man City put five past Everton", "match_result"),
        ("Ten-man Villa earn win at Chelsea", "match_result"),
        ("'We could have done better' - Alonso on Chelsea defeat", "football_news_analysis"),
        ("Emery praises Villa spirit after Chelsea win", "football_news_analysis"),
        ("Premier League fixtures and predictions", "preview_prediction"),
        ("Alysson scores twice as 10-man Villa beat Chelsea", "match_result"),
        ("Van Veen breezes through after Anderson, Van Barneveld roll back the years", None),
        ("Arsenal U21 and Crystal Palace U21 knocked out", "match_result"),
        ("Chelsea agree deal to sign new striker", "transfer_news"),
    ]
    for title, expected in cases:
        story = {"title": title, "description": ""}
        if expected is None:
            assert not is_football(story), (title, "should not be football")
        else:
            assert classify(story) == expected, (title, expected, classify(story))

    assert is_football({"title": "Arsenal U21 and Crystal Palace U21 knocked out", "description": ""})
    sample = [
        {"source": "BBC Sport", "title": "Chelsea beat Arsenal 2-1", "link": "https://a.test/1",
         "description": "Chelsea beat Arsenal", "published_ts": 3},
        {"source": "Sky Sports", "title": "Chelsea beat Arsenal 2-1 in London", "link": "https://b.test/2",
         "description": "Longer matching report about Chelsea and Arsenal", "published_ts": 2},
    ]
    assert len(dedupe(sample)) == 1
    packs = content_pack({"title": "Chelsea beat Arsenal 2-1", "description": "Chelsea beat Arsenal in the cup.",
                          "source": "BBC Sport", "link": "https://example.com"})
    assert packs["category"] == "match_result" and len(packs["segments"]) == 3
    print("[OK] 11 self-tests passed")

def main() -> int:
    self_test()
    raw: list[dict[str, Any]] = []
    for source, url in FEEDS.items():
        raw.extend(fetch(source, url))
    unique = dedupe(raw)
    stories = select(unique)
    packs = [content_pack(story) for story in stories[:MAX_PACKS]]
    write_reports(stories, packs)
    print(f"[DONE] V{VERSION}: {len(raw)} raw, {len(unique)} unique, {len(stories)} selected.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
