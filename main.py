#!/usr/bin/env python3
"""AI Football Automation V4.10 - RSS collection and rule-based content preparation."""
from __future__ import annotations
import json, re
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit, urlunsplit

VERSION = "4.10"
MAX_STORIES = 10
MAX_PER_SOURCE = 6
OUT = Path("output")
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports": "https://www.skysports.com/rss/12040",
}
CLUBS = [
    "arsenal", "aston villa", "villa", "bournemouth", "brentford", "brighton", "burnley",
    "chelsea", "crystal palace", "everton", "fulham", "leeds united", "liverpool",
    "manchester city", "man city", "manchester united", "man utd", "newcastle",
    "nottingham forest", "sunderland", "tottenham", "west ham", "wolves",
    "barcelona", "real madrid", "atletico madrid", "real betis", "sevilla",
    "bayern munich", "borussia dortmund", "bayer leverkusen", "rb leipzig",
    "ac milan", "juventus", "napoli", "roma", "psg", "paris saint-germain",
    "celtic", "rangers", "inter miami", "inter milan",
]
CLUB_ALIASES = {
    "man utd": "manchester united", "manchester united": "manchester united",
    "man city": "manchester city", "manchester city": "manchester city",
    "villa": "aston villa", "aston villa": "aston villa",
    "psg": "paris saint-germain", "paris saint-germain": "paris saint-germain",
}
FOOTBALL_TERMS = (
    "football", "soccer", "premier league", "champions league", "europa league",
    "conference league", "fa cup", "carabao cup", "la liga", "serie a",
    "bundesliga", "ligue 1", "world cup", "copa america", "afcon", "fifa", "uefa",
    "goalkeeper", "striker", "midfielder", "defender", "hat-trick", "hat trick",
    "red card", "yellow card", "offside", "clean sheet", "women's super league",
    "wsl", "u21", "under-21", "under 21",
)
OTHER_SPORTS = ("darts", "snooker", "formula 1", "rugby", "cricket", "tennis",
                "golf", "boxing", "nba", "basketball", "ice hockey")
PREVIEW = ("preview", "prediction", "predictions", "team news", "predicted line-up",
           "predicted lineup", "fixture preview", "who will win", "starting xi")
RUMOUR = (
    "linked with", "interested in", "interest in", "target", "monitoring",
    "considering", "consider move", "consider a move", "could move", "may sign",
    "reportedly", "rumour", "rumor", "talks over", "wants to sign", "want to sign",
    "eyeing", "gossip", "paper talk", "papers:", "set to join", "set to rejoin",
    "want amad return", "want to re-sign", "attracting interest", "weighing up",
)
CONFIRMED = (
    "signs for", "signed for", "joins", "joined", "deal agreed", "agreed deal",
    "agree deal", "agrees deal", "completes move", "completed move", "officially",
    "announces signing", "announced signing", "loan deal agreed", "club confirms", "confirm", "confirms", "confirmed",
    "club confirmed", "confirm signing", "confirmed signing", "has signed",
    "have signed", "has joined", "have joined", "signs new deal",
)
TRANSFER = (
    "transfer", "signing", "signs for", "signed for", "joins", "joined",
    "deal agreed", "bid", "loan move", "contract extension", "contract talks",
    "transfer target", "interest in", "agrees deal", "agree deal", "linked with",
    "monitoring", "rejoin", "re-join", "re-sign", "returns to", "return to",
    "gossip", "paper talk", "papers:", "want amad return", "consider move",
    "consider a move", "set to join", "set to rejoin", "weighing up", "target",
)
RESULT = re.compile(
    r"\b(?:beat|beats|beaten|defeat|defeats|defeated|won|wins|win|lost|lose|"
    r"draw|drew|held to a draw|thrashed|crushed|stunned|knocked out|eliminated|"
    r"crash out|crashes out|crashed out|advance|advances|progress|progresses|"
    r"edge|edges|see off|saw off|put .+ past)\b", re.I)
ATTRIBUTION = re.compile(r"\b(?:says|said|tells|told|admits|admitted|reveals|revealed|"
                         r"warns|praises|backs|questions|responds|claims|speaks)\b", re.I)
BROADCAST = ("live on sky", "live on tv", "broadcast", "shown live", "tv schedule",
             "live coverage", "televised")

def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", s or "")).strip()

def norm(s):
    return re.sub(r"[^a-z0-9 ]+", " ", clean(s).lower()).strip()

def timestamp(s):
    try:
        d = parsedate_to_datetime(s)
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except Exception:
        return 0.0

def football(story):
    title, desc = norm(story.get("title", "")), norm(story.get("description", ""))
    alltext = title + " " + desc
    explicit = any(x in alltext for x in FOOTBALL_TERMS)
    club = any(re.search(r"(?<!\w)" + re.escape(x) + r"(?!\w)", title) for x in CLUBS)
    if any(x in alltext for x in OTHER_SPORTS) and not explicit:
        return False
    return explicit or club

def clubs_in(text):
    t = norm(text)
    found = set()
    for c in CLUBS:
        if re.search(r"(?<!\w)" + re.escape(c) + r"(?!\w)", t):
            found.add(CLUB_ALIASES.get(c, c))
    return found

def classify(story):
    title = clean(story.get("title", ""))
    t, d = norm(title), norm(story.get("description", ""))
    full = t + " " + d
    if any(x in full for x in BROADCAST):
        return "fixture_broadcast"
    has_transfer_context = any(x in full for x in TRANSFER)
    if has_transfer_context:
        # Confirm only when source text contains a clear official/completed action.
        if any(x in full for x in CONFIRMED):
            return "confirmed_transfer"
        if any(x in full for x in RUMOUR):
            return "transfer_rumour"
        return "transfer_news"
    if any(x in full for x in PREVIEW):
        return "preview_prediction"
    score = bool(re.search(r"\b\d{1,2}\s*[-–:]\s*\d{1,2}\b", t))
    has_result = bool(RESULT.search(t))
    if ATTRIBUTION.search(title) and not score:
        return "football_news_analysis"
    if has_result and (score or len(clubs_in(t)) >= 2 or any(x in t for x in
        ("knocked out", "eliminated", "crash out", "crashes out", "crashed out"))):
        return "match_result"
    if RESULT.search(d) and (len(clubs_in(t + " " + d)) >= 2 or score):
        return "match_result"
    return "football_news_analysis"

def canonical(url):
    try:
        p = urlsplit(url)
        return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", ""))
    except Exception:
        return url

def fetch(source, url):
    try:
        req = Request(url, headers={"User-Agent": "AI-Football-Automation/4.10"})
        with urlopen(req, timeout=20) as response:
            root = ET.fromstring(response.read())
    except Exception as e:
        print(f"[WARN] {source} feed unavailable: {e}")
        return []
    result = []
    for item in root.findall(".//item"):
        title, link = clean(item.findtext("title", "")), clean(item.findtext("link", ""))
        desc, pub = clean(item.findtext("description", "")), clean(item.findtext("pubDate", ""))
        if title and link:
            result.append({"source": source, "title": title, "link": link,
                           "description": desc, "pub_date": pub, "published_ts": timestamp(pub)})
    return result

def sim(a, b):
    x, y = norm(a), norm(b)
    if not x or not y: return 0.0
    seq = SequenceMatcher(None, x, y).ratio()
    sx, sy = set(x.split()), set(y.split())
    return max(seq, len(sx & sy) / max(1, len(sx | sy)))

def person_tokens(text):
    """Extract likely name tokens from title and RSS summary, excluding common football words."""
    words = re.findall(r"\b[A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?\b", clean(text))
    stop = {
        "Papers", "Premier", "League", "Club", "Women", "United", "City", "England",
        "Striker", "Manager", "Football", "Transfer", "Report", "Reports", "Wednesday",
        "Tuesday", "Monday", "Thursday", "Friday", "Saturday", "Sunday", "January",
        "February", "March", "April", "May", "June", "July", "August", "September",
        "October", "November", "December", "Sky", "Sports", "BBC", "Sport",
    }
    return {w.lower() for w in words if w not in stop and len(w) > 2}

def is_transfer_story(story):
    text = norm(story.get("title", "") + " " + story.get("description", ""))
    return any(x in text for x in TRANSFER)

def is_duplicate(a, b):
    ua, ub = canonical(a.get("link", "")), canonical(b.get("link", ""))
    if ua and ua == ub: return True
    ta, tb = a.get("title", ""), b.get("title", "")
    s = sim(ta, tb)
    shared_clubs = clubs_in(ta) & clubs_in(tb)
    if s >= 0.86 or (s >= 0.68 and bool(shared_clubs)):
        return True
    # Cross-feed transfer duplicate: compare title + summary, but require a shared
    # likely player name and a shared club OR a very close transfer-action context.
    if is_transfer_story(a) and is_transfer_story(b):
        text_a = ta + " " + a.get("description", "")
        text_b = tb + " " + b.get("description", "")
        shared_people = person_tokens(text_a) & person_tokens(text_b)
        shared_transfer_clubs = clubs_in(text_a) & clubs_in(text_b)
        action_words = ("join", "joined", "sign", "signed", "rejoin", "return",
                        "move", "deal", "loan", "transfer", "target", "consider")
        actions_a = {x for x in action_words if x in norm(text_a)}
        actions_b = {x for x in action_words if x in norm(text_b)}
        if shared_people and (shared_transfer_clubs or (actions_a & actions_b)):
            return True
    return False

def dedupe(items):
    keep = []
    for item in sorted(items, key=lambda x: (len(x.get("description", "")), x.get("published_ts", 0)), reverse=True):
        if not any(is_duplicate(item, old) for old in keep):
            keep.append(item)
    return keep

def select(items):
    eligible = sorted((x for x in items if football(x)),
                      key=lambda x: x.get("published_ts", 0), reverse=True)
    chosen, counts = [], Counter()
    for x in eligible:
        if counts[x.get("source", "Unknown")] >= MAX_PER_SOURCE: continue
        if any(is_duplicate(x, old) for old in chosen): continue
        chosen.append(x); counts[x.get("source", "Unknown")] += 1
        if len(chosen) >= MAX_STORIES: break
    return chosen

def content_pack(story):
    title, desc = clean(story.get("title", "")), clean(story.get("description", ""))
    category = classify(story)
    if category == "match_result":
        opening = "Match result: " + title
        tags = "#Football #MatchResult #FootballNews #FootballShorts"
        fallback = "The reported result is the key takeaway. Check the linked source for the full match report."
    elif category in ("confirmed_transfer", "transfer_rumour", "transfer_news"):
        labels = {"confirmed_transfer":"Confirmed transfer update",
                  "transfer_rumour":"Transfer rumour update",
                  "transfer_news":"Transfer news update"}
        opening = labels[category] + ": " + title
        tags = "#Football #TransferNews #FootballShorts"
        fallback = {
            "confirmed_transfer":"The source presents this as an official or completed move. Check the report for the contract and registration details.",
            "transfer_rumour":"This is reported transfer interest, not confirmation of a completed deal.",
            "transfer_news":"This is a transfer-related report. The feed does not establish that a deal is complete.",
        }[category]
    elif category == "preview_prediction":
        opening = "Match preview: " + title
        tags = "#Football #MatchPreview #FootballNews #FootballShorts"
        fallback = "This is a preview, not a confirmed result. Check team news before kick-off."
    elif category == "fixture_broadcast":
        opening = "Fixture broadcast update: " + title
        tags = "#Football #Fixtures #FootballNews #FootballShorts"
        fallback = "This update is about where fixtures will be shown, not a change to the match result."
    else:
        opening = title
        tags = "#Football #FootballNews #Soccer #FootballShorts"
        fallback = "For the full context, use the source link and check the details in the original report."
    sentences = re.split(r"(?<=[.!?])\s+", desc) if desc else []
    details = [x.strip() for x in sentences if x.strip()]
    detail1 = details[0] if details else "The RSS feed provides the headline but no additional summary details."
    # Prefer a second source-provided sentence. Otherwise use a concise, category-aware
    # context line, explicitly marked as context in verification_note.
    detail2 = " ".join(details[1:]).strip() if len(details) > 1 else fallback
    return {
        "category": category, "title": title, "source": story.get("source", ""),
        "source_url": story.get("link", ""), "description": desc,
        "video_length": "30 seconds",
        "segments": [
            {"time":"0-10 sec", "voiceover":opening[:450]},
            {"time":"10-20 sec", "voiceover":detail1[:450]},
            {"time":"20-30 sec", "voiceover":detail2[:450]},
        ],
        "caption": title + "\n\nFollow for more football updates.",
        "hashtags": tags,
        "verification_note": "Rule-based script from RSS title/description only. If the final segment is a fallback, it is contextual guidance, not a reported fact. Verify the original source before publishing."
    }

def write_outputs(stories, packs, raw_count, unique_count):
    OUT.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    counts = Counter(p["category"] for p in packs)
    report = {"version": VERSION, "generated_utc": datetime.now(timezone.utc).isoformat(),
              "raw_items": raw_count, "unique_items": unique_count,
              "selected_stories": len(stories), "content_packs": len(packs),
              "category_counts": dict(counts),
              "source_counts": dict(Counter(s.get("source", "Unknown") for s in stories)),
              "stories": stories}
    (OUT/f"football-report-v{VERSION}-{stamp}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT/f"content-pack-v{VERSION}-{stamp}.json").write_text(json.dumps(packs, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"# AI Football News Report V{VERSION}", "", f"Generated UTC: {report['generated_utc']}",
          f"Raw items: {raw_count}", f"Unique items: {unique_count}",
          f"Selected stories: {len(stories)}", f"Content packs: {len(packs)}", "", "## Categories"]
    md += [f"- {k}: {v}" for k,v in counts.items()]
    md += ["", "## Stories"]
    for i,s in enumerate(stories,1):
        md += [f"### {i}. {s['title']}", f"- Source: {s['source']}",
               f"- Category: {classify(s)}", f"- Published: {s['pub_date']}",
               f"- Link: {s['link']}", f"- Summary: {s['description']}", ""]
    (OUT/f"football-report-v{VERSION}-{stamp}.md").write_text("\n".join(md), encoding="utf-8")
    cm = [f"# 30-Second Content Packs V{VERSION}", ""]
    for i,p in enumerate(packs,1):
        cm += [f"## {i}. {p['title']}", f"- Category: {p['category']}",
               f"- Source: {p['source']}", f"- Link: {p['source_url']}", "",
               *[f"- **{s['time']}:** {s['voiceover']}" for s in p["segments"]],
               "", f"**Caption:** {p['caption']}", "", f"**Hashtags:** {p['hashtags']}",
               "", f"**Note:** {p['verification_note']}", ""]
    (OUT/f"content-pack-v{VERSION}-{stamp}.md").write_text("\n".join(cm), encoding="utf-8")
    print(f"[OK] Wrote four V{VERSION} reports to {OUT}/")

def self_test():
    tests = [
        ({"title":"Man City put five past Everton","description":"Manchester City beat Everton 5-0."},"match_result"),
        ({"title":"Ten-man Villa earn win at Chelsea","description":"Aston Villa win."},"match_result"),
        ({"title":"'We could have done better' - Alonso on Chelsea defeat","description":"Alonso said the team could improve."},"football_news_analysis"),
        ({"title":"Emery praises Villa spirit after Chelsea win","description":"Unai Emery praised the players."},"football_news_analysis"),
        ({"title":"Premier League fixtures and predictions","description":"Preview and predictions."},"preview_prediction"),
        ({"title":"Alysson scores twice as 10-man Villa beat Chelsea","description":"Aston Villa beat Chelsea."},"match_result"),
        ({"title":"Arsenal U21 and Crystal Palace U21 knocked out","description":"Both teams are eliminated."},"match_result"),
        ({"title":"Chelsea agree deal to sign a new striker","description":"Chelsea have agreed a deal."},"confirmed_transfer"),
        ({"title":"Sunderland want Amad return - Wednesday's gossip","description":"Sunderland want Amad to return."},"transfer_rumour"),
        ({"title":"Man Utd consider move for England striker Ivan Toney","description":"Manchester United are considering a move for Ivan Toney."},"transfer_rumour"),
        ({"title":"Papers: Ivan Toney a target for Man Utd","description":"Manchester United are considering Ivan Toney."},"transfer_rumour"),
        ({"title":"Sam Kerr to rejoin Chelsea","description":"Chelsea confirm Sam Kerr is returning."},"confirmed_transfer"),
        ({"title":"Club legend Kerr set to rejoin Chelsea Women","description":"Sam Kerr is reportedly set to return to Chelsea."},"transfer_rumour"),
        ({"title":"Arsenal's clashes with Man Utd and Liverpool among games live on Sky in February","description":"Games will be shown live on Sky."},"fixture_broadcast"),
    ]
    for story, expected in tests:
        actual = classify(story)
        assert actual == expected, (story["title"], actual, expected)
    assert not football({"title":"Van Veen breezes through after Anderson, Van Barneveld roll back the years","description":"Darts championship"})
    t1 = {"title":"Man Utd consider move for England striker Ivan Toney","description":"Manchester United are considering a move for Ivan Toney.","link":"https://a.test/1"}
    t2 = {"title":"Papers: Ivan Toney a target for Man Utd","description":"Manchester United are considering Ivan Toney.","link":"https://b.test/2"}
    assert is_duplicate(t1, t2), "Ivan Toney cross-feed duplicate not detected"
    k1 = {"title":"Kerr to rejoin Chelsea - just six months after leaving","description":"Sam Kerr returns to Chelsea.","link":"https://a.test/3"}
    k2 = {"title":"Club legend Kerr to rejoin Chelsea Women","description":"Sam Kerr is returning to Chelsea.","link":"https://b.test/4"}
    assert is_duplicate(k1, k2), "Sam Kerr cross-feed duplicate not detected"
    assert not is_duplicate({"title":"Arsenal announce new manager","link":"https://a.test/5"},
                            {"title":"Arsenal women win league match","link":"https://b.test/6"})
    p = content_pack({"title":"Chelsea beat Arsenal 2-1","description":"Chelsea beat Arsenal in the cup.",
                      "source":"BBC Sport","link":"https://example.com"})
    assert len(p["segments"]) == 3 and p["category"] == "match_result"
    confirmed_pack = content_pack({"title":"Sam Kerr returns to Chelsea","description":"Chelsea confirm Sam Kerr has signed a new deal."})
    assert confirmed_pack["category"] == "confirmed_transfer"
    assert "official or completed move" in confirmed_pack["segments"][2]["voiceover"]
    print(f"[OK] {len(tests) + 5} self-tests passed")

def main():
    self_test()
    raw = []
    for source, url in FEEDS.items(): raw.extend(fetch(source, url))
    unique = dedupe(raw)
    stories = select(unique)
    packs = [content_pack(s) for s in stories]
    write_outputs(stories, packs, len(raw), len(unique))
    print(f"[DONE] V{VERSION}: {len(raw)} raw, {len(unique)} unique, {len(stories)} selected.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
