#!/usr/bin/env python3
"""AI Football Automation V4.6: RSS collection, deduplication and content packs."""
from __future__ import annotations
import json, re
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

VERSION = "4.6"
MAX_STORIES, MAX_PACKS, MAX_PER_SOURCE, MAX_PER_MATCH = 10, 10, 6, 2
OUTPUT_DIR = Path("output")
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports": "https://www.skysports.com/rss/12040",
}
ALIASES = {
    "Arsenal":["arsenal"], "Aston Villa":["aston villa","villa"], "Bournemouth":["bournemouth"],
    "Brentford":["brentford"], "Brighton":["brighton"], "Burnley":["burnley"], "Chelsea":["chelsea"],
    "Crystal Palace":["crystal palace","palace"], "Everton":["everton"], "Fulham":["fulham"],
    "Leeds United":["leeds"], "Liverpool":["liverpool"], "Manchester City":["manchester city","man city"],
    "Manchester United":["manchester united","man utd","man united"], "Newcastle United":["newcastle"],
    "Nottingham Forest":["nottingham forest","nottm forest"], "Sunderland":["sunderland"],
    "Tottenham":["tottenham","spurs"], "West Ham":["west ham"], "Wolves":["wolves","wolverhampton"],
    "Barcelona":["barcelona","barca"], "Real Madrid":["real madrid"], "Atletico Madrid":["atletico madrid"],
    "Real Betis":["real betis","betis"], "Sevilla":["sevilla"], "Bayern Munich":["bayern munich","bayern"],
    "Borussia Dortmund":["borussia dortmund","dortmund"], "Bayer Leverkusen":["bayer leverkusen","leverkusen"],
    "RB Leipzig":["rb leipzig","leipzig"], "AC Milan":["ac milan"], "Juventus":["juventus"],
    "Napoli":["napoli"], "Roma":["as roma","roma"], "Paris Saint-Germain":["paris saint-germain","psg"],
    "Celtic":["celtic"], "Rangers":["rangers"],
}
PREVIEW = ("preview","predictions","prediction","team news","predicted line-up","predicted lineup",
           "match preview","fixture preview","who will win","pre-match","before the match")
RESULT = ("beat","beats","beaten","defeat","defeats","defeated","win","wins","won","draw","draws",
          "drew","lose","loses","lost","thrash","thrashed","held","edge","edges","survive",
          "survives","crush","crushed","stun","stuns","stunned","put past","see off","saw off")
INTERVIEW = (" says "," said "," tells "," told "," admits "," admitted "," reveals "," revealed ",
             " insists "," believes "," warns "," praises "," backs "," questions "," responds ")
TRANSFER = ("transfer","signing","signs for","signed for","joins","joined","deal agreed","bid",
            "loan move","contract extension","contract talks")

def clean(s: str) -> str:
    return re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",s or "")).strip()

def norm(s: str) -> str:
    s=clean(s).lower()
    s=re.sub(r"https?://\S+"," ",s)
    return re.sub(r"\s+"," ",re.sub(r"[^a-z0-9]+"," ",s)).strip()

def date_ts(s: str) -> float:
    try:
        d=parsedate_to_datetime(s)
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except Exception: return 0.0

def fetch(source: str,url: str) -> list[dict[str,Any]]:
    try:
        req=Request(url,headers={"User-Agent":f"AI-Football-Automation/{VERSION}"})
        with urlopen(req,timeout=20) as r: root=ET.fromstring(r.read())
    except Exception as e:
        print(f"[WARN] {source} feed unavailable: {e}"); return []
    out=[]
    for it in root.findall(".//item"):
        title,link=clean(it.findtext("title","")),clean(it.findtext("link",""))
        desc,pub=clean(it.findtext("description","")),clean(it.findtext("pubDate",""))
        if title and link: out.append({"source":source,"title":title,"link":link,
            "description":desc,"pub_date":pub,"published_ts":date_ts(pub)})
    return out

def teams_in(s: str) -> list[str]:
    found=[]
    for club,alts in ALIASES.items():
        if any(re.search(r"(?<![a-z0-9])"+re.escape(a)+r"(?![a-z0-9])",s.lower()) for a in alts):
            found.append(club)
    return found

def is_football(s: dict[str,Any]) -> bool:
    t=norm(s.get("title","")+" "+s.get("description",""))
    terms=("football","soccer","premier league","champions league","europa league","fa cup",
           "carabao cup","la liga","serie a","bundesliga","ligue 1","world cup","copa america",
           "afcon","fifa","uefa","transfer","manager","goalkeeper","striker","midfielder","defender","hat trick")
    return any(x in t for x in terms) or bool(teams_in(t))

def classify(s: dict[str,Any]) -> str:
    title=clean(s.get("title","")); t=norm(title+" "+s.get("description",""))
    if any(x in t for x in PREVIEW): return "preview_prediction"
    padded=f" {norm(title)} "
    if any(x in padded for x in INTERVIEW):
        return "football_news_analysis"
    ts=teams_in(title)
    score=bool(re.search(r"\b\d{1,2}\s*[-–:]\s*\d{1,2}\b",title))
    if ((len(ts)>=2 or score) and (any(x in t for x in RESULT) or re.search(r"\bput\s+\w+\s+past\b",t))): return "match_result"
    if any(x in t for x in TRANSFER):
        return "football_news_analysis"
    return "football_news_analysis"

def canon(url: str) -> str:
    try:
        p=urlsplit(url); return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip("/"),"",""))
    except Exception: return url

def sim(a: dict[str,Any],b: dict[str,Any]) -> float:
    x,y=norm(a.get("title","")),norm(b.get("title",""))
    if not x or not y: return 0.0
    wx,wy=set(x.split()),set(y.split())
    return max(SequenceMatcher(None,x,y).ratio(),len(wx&wy)/max(1,len(wx|wy)))

def duplicate(a: dict[str,Any],b: dict[str,Any]) -> bool:
    if canon(a.get("link",""))==canon(b.get("link","")): return True
    score=sim(a,b)
    if score>=0.62: return True
    shared=set(norm(a.get("title","")).split())&set(norm(b.get("title","")).split())
    return bool(set(teams_in(a.get("title","")))&set(teams_in(b.get("title","")))) and len(shared)>=5 and score>=0.43

def dedupe(items: list[dict[str,Any]]) -> list[dict[str,Any]]:
    kept=[]
    for item in sorted(items,key=lambda x:len(x.get("description","")),reverse=True):
        if not any(duplicate(item,k) for k in kept): kept.append(item)
    return kept

def event(s: dict[str,Any]) -> str:
    ts=sorted(teams_in(s.get("title","")))
    return "|".join(ts[:2]) if len(ts)>=2 else ""

def select(items: list[dict[str,Any]]) -> list[dict[str,Any]]:
    eligible=sorted((x for x in items if is_football(x)),key=lambda x:x.get("published_ts",0),reverse=True)
    out=[]; sources=Counter(); events=Counter()
    for x in eligible:
        src=x.get("source","Unknown"); ev=event(x)
        if sources[src]>=MAX_PER_SOURCE or (ev and events[ev]>=MAX_PER_MATCH): continue
        out.append(x); sources[src]+=1
        if ev: events[ev]+=1
        if len(out)>=MAX_STORIES: break
    if len(out)<MAX_STORIES:
        links={canon(x.get("link","")) for x in out}
        for x in eligible:
            u=canon(x.get("link",""))
            if u not in links: out.append(x); links.add(u)
            if len(out)>=MAX_STORIES: break
    return out

def content_pack(s: dict[str,Any]) -> dict[str,Any]:
    title,desc=s["title"],s.get("description",""); cat=classify(s)
    if cat=="match_result":
        hook,angle=f"What a result! {title}","Explain the key turning point, standout performers and what the result means."
    elif cat=="preview_prediction":
        hook,angle=f"Match preview: {title}","Cover team news, recent form, key players and a balanced prediction."
    else: hook,angle=title,"Explain the main development, the people involved and why it matters."
    tags="#Football #FootballNews #Soccer #FootballShorts"
    if cat=="match_result": tags+=" #MatchReaction"
    if cat=="preview_prediction": tags+=" #MatchPreview"
    return {"category":cat,"title":title,"source":s.get("source",""),"source_url":s.get("link",""),
        "description":desc,"video_length":"30 seconds",
        "segments":[{"time":"0-10 sec","voiceover":hook},{"time":"10-20 sec","voiceover":(desc or title)[:420]},
                    {"time":"20-30 sec","voiceover":angle}],
        "caption":title+"\n\nFollow for more football updates.","hashtags":tags}

def write_reports(stories: list[dict[str,Any]],packs: list[dict[str,Any]]) -> None:
    OUTPUT_DIR.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    counts=Counter(p["category"] for p in packs)
    report={"version":VERSION,"generated_utc":datetime.now(timezone.utc).isoformat(),
        "stories_found":len(stories),"content_packs":len(packs),"category_counts":dict(counts),
        "source_counts":dict(Counter(s.get("source","Unknown") for s in stories)),"stories":stories}
    rj=OUTPUT_DIR/f"football-report-v{VERSION}-{stamp}.json"
    rm=OUTPUT_DIR/f"football-report-v{VERSION}-{stamp}.md"
    pj=OUTPUT_DIR/f"content-pack-v{VERSION}-{stamp}.json"
    pm=OUTPUT_DIR/f"content-pack-v{VERSION}-{stamp}.md"
    rj.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    pj.write_text(json.dumps(packs,ensure_ascii=False,indent=2),encoding="utf-8")
    lines=[f"# AI Football News Report (V{VERSION})","",f"Generated UTC: {report['generated_utc']}",
           f"Selected stories: {len(stories)}",f"Content packs: {len(packs)}","","## Category counts"]
    lines += [f"- {k}: {v}" for k,v in counts.items()]
    lines += ["","## Selected stories",""]
    for i,s in enumerate(stories,1):
        lines += [f"### {i}. {s['title']}",f"- Source: {s.get('source','Unknown')}",
            f"- Category: {classify(s)}",f"- Published: {s.get('pub_date','Unknown')}",
            f"- Link: {s.get('link','')}",f"- Summary: {s.get('description','')}",""]
    rm.write_text("\n".join(lines),encoding="utf-8")
    lines=[f"# 30-Second Football Content Packs (V{VERSION})",""]
    for i,p in enumerate(packs,1):
        lines += [f"## {i}. {p['title']}",f"- Category: {p['category']}",f"- Source: {p['source']}",
                  f"- Link: {p['source_url']}","","### Voiceover"]
        lines += [f"- **{s['time']}:** {s['voiceover']}" for s in p["segments"]]
        lines += ["",f"**Caption:** {p['caption']}","",f"**Hashtags:** {p['hashtags']}",""]
    pm.write_text("\n".join(lines),encoding="utf-8")
    print("[OK] Reports written:",rj,rm,pj,pm)

def self_test() -> None:
    tests=[
        ("Man City put five past Everton","match_result"),
        ("Ten-man Villa earn win at Chelsea","match_result"),
        ("'We could have done better' - Alonso on Chelsea defeat","football_news_analysis"),
        ("Emery praises Villa spirit after Chelsea win","football_news_analysis"),
        ("Premier League fixtures and predictions","preview_prediction"),
        ("Alysson scores twice as 10-man Villa beat Chelsea","match_result"),
    ]
    for title,expected in tests:
        actual=classify({"title":title,"description":""})
        assert actual==expected,(title,expected,actual)
    sample=[
        {"source":"BBC Sport","title":"Chelsea beat Arsenal 2-1","link":"https://a.test/1",
         "description":"Chelsea beat Arsenal","published_ts":3},
        {"source":"Sky Sports","title":"Chelsea beat Arsenal 2-1 in London","link":"https://b.test/2",
         "description":"Longer matching report about Chelsea and Arsenal","published_ts":2},
    ]
    assert len(dedupe(sample))==1
    print("[OK] 7 self-tests passed")

def main() -> int:
    self_test(); raw=[]
    for source,url in FEEDS.items(): raw.extend(fetch(source,url))
    unique=dedupe(raw); stories=select(unique)
    packs=[content_pack(s) for s in stories[:MAX_PACKS]]
    write_reports(stories,packs)
    print(f"[DONE] V{VERSION}: {len(raw)} raw, {len(unique)} unique, {len(stories)} selected.")
    return 0

if __name__=="__main__": raise SystemExit(main())
