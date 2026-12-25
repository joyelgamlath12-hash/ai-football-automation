#!/usr/bin/env python3
"""AI Football Automation V4.14 - freshness filtering and precise transfer-intent classification."""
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

VERSION = "4.14"
MAX_STORIES = 10
MAX_PER_SOURCE = 6
MAX_STORY_AGE_DAYS = 14
OUT = Path("output")
FEEDS = {
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "Sky Sports": "https://www.skysports.com/rss/12040",
}
CLUBS = ["arsenal","aston villa","villa","bournemouth","brentford","brighton","burnley","chelsea","crystal palace","everton","fulham","leeds united","liverpool","manchester city","man city","manchester united","man utd","newcastle","nottingham forest","forest","sunderland","tottenham","west ham","wolves","barcelona","real madrid","atletico madrid","real betis","sevilla","bayern munich","borussia dortmund","bayer leverkusen","rb leipzig","ac milan","juventus","napoli","roma","psg","paris saint-germain","celtic","rangers","inter miami","inter milan"]
CLUB_ALIASES = {"man utd":"manchester united","manchester united":"manchester united","man city":"manchester city","manchester city":"manchester city","villa":"aston villa","aston villa":"aston villa","psg":"paris saint-germain","paris saint-germain":"paris saint-germain"}
FOOTBALL_TERMS = ("football","soccer","premier league","champions league","europa league","conference league","fa cup","carabao cup","la liga","serie a","bundesliga","ligue 1","world cup","copa america","afcon","fifa","uefa","goalkeeper","striker","midfielder","defender","hat-trick","hat trick","red card","yellow card","offside","clean sheet","women's super league","wsl","u21","under-21","under 21")
OTHER_SPORTS = ("darts","snooker","formula 1","rugby","cricket","tennis","golf","boxing","nba","basketball","ice hockey")
PREVIEW = ("preview","prediction","predictions","team news","predicted line-up","predicted lineup","fixture preview","who will win","starting xi")
# Uncertain language takes precedence over completed-action words.
RUMOUR = ("linked with","interested in","interest in","target","monitoring","considering","consider move","consider a move","could move","may sign","reportedly","rumour","rumor","talks over","wants to sign","want to sign","eyeing","gossip","paper talk","papers:","set to join","set to rejoin","set to re-sign","set to re sign","want amad return","want to re-sign","attracting interest","weighing up","loan interest","could join","may join","keen on","covet","covets","could be on the move","set to sign","set to extend")
CONFIRMED = ("re-sign","re-signs","re-signed","has re-signed","have re-signed","re sign","re signs","re signed","has re signed","have re signed","rejoin","rejoins","rejoined","has rejoined","have rejoined","signs for","signed for","joins","joined","deal agreed","agreed deal","agree deal","agrees deal","completes move","completed move","officially","announces signing","announced signing","loan deal agreed","club confirms","confirm signing","confirmed signing","has signed","have signed","has joined","have joined","signs new deal","signs new","signs a new contract","signs new contract","extends stay","extends his stay","extends her stay","extends their stay","has extended","have extended","new contract agreed")
TRANSFER = ("transfer","signing","signs for","signed for","joins","joined","deal agreed","bid","loan move","loan offer","offer turned down","contract extension","contract talks","new contract","extends stay","extend stay","transfer target","interest in","agrees deal","agree deal","linked with","monitoring","rejoin","re-join","re-sign","re sign","returns to","return to","gossip","paper talk","papers:","want amad return","consider move","considering","consider a move","set to join","set to rejoin","weighing up","target","move for","move as","loan deal","loan bid","extends","extend","new contract","signs new contract","sign a new contract","signs new")
RESULT = re.compile(r"\b(?:beat|beats|beaten|defeat|defeats|defeated|won|wins|win|lost|lose|draw|drew|held to a draw|thrashed|crushed|stunned|knocked out|eliminated|crash out|crashes out|crashed out|advance|advances|progress|progresses|edge|edges|see off|saw off|put .+ past)\b", re.I)
ATTRIBUTION = re.compile(r"\b(?:says|said|tells|told|admits|admitted|reveals|revealed|warns|praises|backs|questions|responds|claims|speaks)\b", re.I)
BROADCAST = ("live on sky","live on tv","broadcast","shown live","tv schedule","live coverage","televised")
FINANCIAL_RESTRICTION = ("transfer fee restriction","transfer restrictions","transfer embargo","embargo on transfers","cannot pay fees","unable to pay transfer fees","financial restrictions on transfers","registration embargo")
INJURY = ("injury","injured","injury setback","ruled out","ruled-out","out for","out until","sidelined","surgery","operation","fitness test","hamstring","knee ligament","ankle problem","concussion","return to action","return from injury")
AWARD = ("highest honour","highest honor","honour","honor","awarded","award","receives award","receiving award","named in honours","new year honours","birthday honours","knighthood"," mbe ","obe ","cbe ")
TRANSFER_INTENT = ("transfer","signing","signs for","signed for","joins","joined","deal agreed","bid","loan move","loan offer","offer turned down","contract extension","contract talks","new contract","extends stay","extend stay","transfer target","interest in","agrees deal","agree deal","linked with","monitoring","rejoin","re-join","re-sign","re sign","returns to","return to","gossip","paper talk","papers:","want amad return","consider move","considering","consider a move","set to join","weighing up","target","move for","move as","loan deal","loan bid","extends","signs new contract","sign a new contract","signs new")
TRANSFER_ACTION = ("sign","signed","signs","joins","joined","rejoin","rejoined","re-sign","re-signed","deal","transfer","loan","bid","move","contract","extends","extension","target","interest","linked","consider","monitor","return")
RESULT_CONTEXT = ("full time","final score","match report","won","wins","beat","beats","defeat","defeated","lost","loss","draw","drew","thrashed","crushed","stunned","knocked out","eliminated","put five past","put four past","put three past","put two past")

def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", s or "")).strip()
def norm(s):
    return re.sub(r"[^a-z0-9 ]+", " ", clean(s).lower()).strip()
def timestamp(s):
    try:
        d=parsedate_to_datetime(s)
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except Exception: return 0.0
def football(story):
    title,desc=norm(story.get("title","")),norm(story.get("description",""))
    alltext=title+" "+desc
    explicit=any(x in alltext for x in FOOTBALL_TERMS)
    club=any(re.search(r"(?<!\w)"+re.escape(x)+r"(?!\w)",title) for x in CLUBS)
    if any(x in alltext for x in OTHER_SPORTS) and not explicit: return False
    return explicit or club
def clubs_in(text):
    t=norm(text); found=set()
    for c in CLUBS:
        if re.search(r"(?<!\w)"+re.escape(c)+r"(?!\w)",t): found.add(CLUB_ALIASES.get(c,c))
    return found
def classify(story):
    title=clean(story.get("title","")); t,d=norm(title),norm(story.get("description","")); full=t+" "+d
    # Specific non-transfer events must win before broad football/transfer language.
    if any(x in full for x in INJURY):
        return "injury_update"
    if any(x in full for x in AWARD):
        return "player_award"
    if any(x in full for x in BROADCAST):
        return "fixture_broadcast"
    if any(x in full for x in FINANCIAL_RESTRICTION):
        return "club_financial_news"
    # A transfer label requires a concrete action, named club/player context,
    # or explicit transfer-reporting phrase; "transfer window" alone is not enough.
    has_transfer=any(x in full for x in TRANSFER_INTENT)
    transfer_context=bool(clubs_in(full)) and bool(person_tokens(title+" "+story.get("description","")))
    # A clearly stated loan-offer decision is transfer news even when the RSS
    # headline omits the player's name (e.g. "Norwich loan offer for goalkeeper turned down").
    loan_offer_decision = (
        any(x in full for x in ("loan offer", "loan bid"))
        and any(x in full for x in ("turned down", "rejected", "accepted", "made"))
        and any(x in full for x in ("goalkeeper", "keeper", "player", "loan"))
    )
    if loan_offer_decision:
        return "transfer_news"
    if has_transfer and transfer_context:
        if any(x in full for x in ("offer turned down","loan offer","bid rejected")):
            return "transfer_news"
        if any(x in full for x in RUMOUR):
            return "transfer_rumour"
        if any(x in full for x in CONFIRMED):
            return "confirmed_transfer"
        return "transfer_news"
    if any(x in full for x in PREVIEW):
        return "preview_prediction"
    score=bool(re.search(r"\\b\\d{1,2}\\s*[-–:]\\s*\\d{1,2}\\b",t))
    title_has_result=bool(RESULT.search(t))
    knockout=any(x in t for x in ("knocked out","eliminated","crash out","crashes out","crashed out"))
    two_teams=len(clubs_in(t))>=2
    if score and (two_teams or any(x in full for x in FOOTBALL_TERMS)):
        return "match_result"
    if title_has_result and (two_teams or knockout) and not ATTRIBUTION.search(title):
        return "match_result"
    desc_score=bool(re.search(r"\\b\\d{1,2}\\s*[-–:]\\s*\\d{1,2}\\b",d))
    desc_result=bool(RESULT.search(d))
    if (desc_score or desc_result) and len(clubs_in(t+" "+d))>=2:
        if not any(x in t for x in ("dilemma","should","who should","is it time","inside ","analysis","reaction","strides","seek ","brilliant season","year")):
            return "match_result"
    if ATTRIBUTION.search(title):
        return "football_news_analysis"
    return "football_news_analysis"

def canonical(url):
    try:
        p=urlsplit(url); return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip("/"),"",""))
    except Exception: return url
def sim(a,b):
    x,y=norm(a),norm(b)
    if not x or not y: return 0.0
    seq=SequenceMatcher(None,x,y).ratio(); sx,sy=set(x.split()),set(y.split())
    return max(seq,len(sx&sy)/max(1,len(sx|sy)))
def person_tokens(text):
    words=re.findall(r"\b[A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?\b",clean(text))
    stop={"Papers","Premier","League","Club","Women","United","City","England","Striker","Manager","Football","Transfer","Report","Reports","Wednesday","Tuesday","Monday","Thursday","Friday","Saturday","Sunday","January","February","March","April","May","June","July","August","September","October","November","December","Sky","Sports","BBC","Sport"}
    return {w.lower() for w in words if w not in stop and len(w)>2}
def is_transfer_story(story):
    text=norm(story.get("title","")+" "+story.get("description",""))
    return any(x in text for x in TRANSFER) or any(x in text for x in ("extends stay","new contract","signs new contract","contract extension"))
def is_duplicate(a,b):
    ua,ub=canonical(a.get("link","")),canonical(b.get("link",""))
    if ua and ua==ub: return True
    ta,tb=a.get("title",""),b.get("title",""); s=sim(ta,tb); shared=clubs_in(ta)&clubs_in(tb)
    if s>=0.86 or (s>=0.68 and bool(shared)): return True
    if is_transfer_story(a) and is_transfer_story(b):
        xa=ta+" "+a.get("description",""); xb=tb+" "+b.get("description","")
        people=person_tokens(xa)&person_tokens(xb); teams=clubs_in(xa)&clubs_in(xb)
        actions=("join","joined","sign","signed","rejoin","return","move","deal","loan","transfer","target","consider")
        aa={x for x in actions if x in norm(xa)}; ab={x for x in actions if x in norm(xb)}
        if people and (teams or aa&ab): return True
    return False
def dedupe(items):
    keep=[]
    for item in sorted(items,key=lambda x:(len(x.get("description","")),x.get("published_ts",0)),reverse=True):
        if not any(is_duplicate(item,old) for old in keep): keep.append(item)
    return keep
NON_NEWS = (
    "football christmas quiz", "quiz", "tell us your stories",
    "cult heroes", "year in", "year's", "year of", "light-hearted",
    "team-mates", "teammates", "firsts", "who is first", "who would be first",
    "best moments", "look back", "your stories", "fan stories", "life as a wag", "all done deals", "transfer window",
    "shortlist to capitalise", "inside the transfer window",
)
CATEGORY_PRIORITY = {
    "match_result": 0, "confirmed_transfer": 1, "transfer_news": 2,
    "injury_update": 3, "transfer_rumour": 4, "preview_prediction": 5,
    "fixture_broadcast": 6, "football_news_analysis": 7, "player_award": 8, "club_financial_news": 9,
}

def is_editorial_noise(story):
    title = norm(story.get("title", ""))
    desc = norm(story.get("description", ""))
    combined = title + " " + desc
    return any(norm(term) in combined for term in NON_NEWS)

def select(items):
    # Exclude stale RSS backlog so old seasonal transfer features do not crowd out current news.
    now = datetime.now(timezone.utc).timestamp()
    cutoff = now - MAX_STORY_AGE_DAYS * 86400
    fresh = [x for x in items if not x.get("published_ts") or x.get("published_ts", 0) >= cutoff]
    # Filter low-value engagement/quiz/round-up posts, then prioritize factual news.
    eligible = [x for x in fresh if football(x) and not is_editorial_noise(x)]
    eligible.sort(key=lambda x: (
        CATEGORY_PRIORITY.get(classify(x), 9),
        0 if x.get("published_ts") else 1,
        -x.get("published_ts", 0),
        -len(clean(x.get("description", "")))
    ))
    chosen, counts = [], Counter()
    for x in eligible:
        source = x.get("source", "Unknown")
        if counts[source] >= MAX_PER_SOURCE or any(is_duplicate(x, old) for old in chosen):
            continue
        chosen.append(x)
        counts[source] += 1
        if len(chosen) >= MAX_STORIES:
            break
    return chosen
def content_pack(story):
    title,desc=clean(story.get("title","")),clean(story.get("description","")); category=classify(story)
    templates={
      "match_result":("Match result: "+title,"#Football #MatchResult #FootballNews #FootballShorts","The RSS summary does not provide enough verified detail for another factual segment. Check the linked match report."),
      "confirmed_transfer":("Confirmed transfer update: "+title,"#Football #TransferNews #FootballShorts","The feed describes a completed signing or contract update. Verify the club announcement and registration details before publishing."),
      "transfer_rumour":("Transfer rumour update: "+title,"#Football #TransferRumours #FootballShorts","This is reported interest or speculation, not confirmation of a completed deal."),
      "transfer_news":("Transfer news update: "+title,"#Football #TransferNews #FootballShorts","This is transfer-related reporting, but the feed does not establish that a deal is complete."),
      "injury_update":("Injury update: "+title,"#Football #InjuryUpdate #FootballNews #FootballShorts","The feed reports an injury or fitness issue. Check the original report for the player's expected return and latest medical update."),
      "player_award":("Football award update: "+title,"#Football #FootballNews #FootballShorts","This is an award or recognition story, not a transfer. Check the source for the award details."),
      "club_financial_news":("Club finance update: "+title,"#Football #ClubNews #FootballBusiness #FootballShorts","This concerns a club's financial or registration restrictions, not a completed player transfer. Check the league statement for the exact conditions."),
      "preview_prediction":("Match preview: "+title,"#Football #MatchPreview #FootballNews #FootballShorts","This is a preview, not a confirmed result. Check team news before kick-off."),
      "fixture_broadcast":("Fixture broadcast update: "+title,"#Football #Fixtures #FootballNews #FootballShorts","This update is about where fixtures will be shown, not a change to the match result."),
      "football_news_analysis":(title,"#Football #FootballNews #Soccer #FootballShorts","The RSS summary is limited. Check the original report for verified details."),
    }
    opening,tags,fallback=templates.get(category,templates["football_news_analysis"])
    sentences=re.split(r"(?<=[.!?])\s+",desc) if desc else []
    details=[x.strip() for x in sentences if x.strip()]
    detail1=details[0] if details else "The RSS feed provides the headline but no additional summary details."
    detail2=" ".join(details[1:]).strip() if len(details)>1 else fallback
    if norm(detail2)==norm(detail1): detail2=fallback
    # Never invent another match/transfer fact when the RSS summary is short.
    # Keep the final segment specific to the story category and clearly framed as verification guidance.
    return {"category":category,"title":title,"source":story.get("source",""),"source_url":story.get("link",""),"description":desc,"video_length":"30 seconds","segments":[{"time":"0-10 sec","voiceover":opening[:450]},{"time":"10-20 sec","voiceover":detail1[:450]},{"time":"20-30 sec","voiceover":detail2[:450]}],"caption":title+"\n\nFollow for more football updates.","hashtags":tags,"verification_note":"Rule-based script from RSS title/description only. No external match verification or AI-generated reporting is performed. Verify the original source before publishing; the final segment may be contextual guidance rather than a reported fact."}

def fetch(source,url):
    try:
        req=Request(url,headers={"User-Agent":"AI-Football-Automation/4.14"})
        with urlopen(req,timeout=20) as response: root=ET.fromstring(response.read())
    except Exception as e:
        print(f"[WARN] {source} feed unavailable: {e}"); return []
    out=[]
    for item in root.findall(".//item"):
        title,link=clean(item.findtext("title","")),clean(item.findtext("link",""))
        desc,pub=clean(item.findtext("description","")),clean(item.findtext("pubDate",""))
        if title and link: out.append({"source":source,"title":title,"link":link,"description":desc,"pub_date":pub,"published_ts":timestamp(pub)})
    return out
def write_outputs(stories,packs,raw_count,unique_count):
    OUT.mkdir(exist_ok=True); stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"); counts=Counter(p["category"] for p in packs)
    report={"version":VERSION,"generated_utc":datetime.now(timezone.utc).isoformat(),"raw_items":raw_count,"unique_items":unique_count,"selected_stories":len(stories),"content_packs":len(packs),"category_counts":dict(counts),"source_counts":dict(Counter(s.get("source","Unknown") for s in stories)),"stories":stories}
    (OUT/f"football-report-v{VERSION}-{stamp}.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    (OUT/f"content-pack-v{VERSION}-{stamp}.json").write_text(json.dumps(packs,ensure_ascii=False,indent=2),encoding="utf-8")
    md=[f"# AI Football News Report V{VERSION}","","Generated UTC: "+report["generated_utc"],f"Raw items: {raw_count}",f"Unique items: {unique_count}",f"Selected stories: {len(stories)}",f"Content packs: {len(packs)}","","## Categories"]
    md += [f"- {k}: {v}" for k,v in counts.items()]; md += ["","## Stories"]
    for i,s in enumerate(stories,1): md += [f"### {i}. {s['title']}",f"- Source: {s['source']}",f"- Category: {classify(s)}",f"- Published: {s['pub_date']}",f"- Link: {s['link']}",f"- Summary: {s['description']}",""]
    (OUT/f"football-report-v{VERSION}-{stamp}.md").write_text("\n".join(md),encoding="utf-8")
    cm=[f"# 30-Second Content Packs V{VERSION}",""]
    for i,p in enumerate(packs,1):
        cm += [f"## {i}. {p['title']}",f"- Category: {p['category']}",f"- Source: {p['source']}",f"- Link: {p['source_url']}","",*[f"- **{s['time']}:** {s['voiceover']}" for s in p["segments"]],"",f"**Caption:** {p['caption']}","","**Hashtags:** "+p["hashtags"],"","**Note:** "+p["verification_note"],""]
    (OUT/f"content-pack-v{VERSION}-{stamp}.md").write_text("\n".join(cm),encoding="utf-8")
    print(f"[OK] Wrote four V{VERSION} reports to {OUT}/")
def self_test():
    tests=[
      ({"title":"'Right place for me' - winger Gassama extends Rangers stay","description":"Djeidi Gassama signs a new contract with Rangers, keeping the winger at Ibrox until the summer of 2030."},"confirmed_transfer"),
      ({"title":"Scot Prem latest: Gassama signs new long-term Rangers deal","description":""},"confirmed_transfer"),
      ({"title":"Serie A interest in Hibs forward Elding - gossip","description":"Serie A club covet Hibs' top scorer and Celtic goalkeeper could be on the move..."},"transfer_rumour"),
      ({"title":"Chelsea re-sign Australia striker Sam Kerr from Gotham FC on a three-and-a-half year deal","description":"Chelsea re-sign Australia striker Sam Kerr from Gotham FC on a three-and-a-half year deal."},"confirmed_transfer"),
      ({"title":"Man Utd consider Toney move as January striker search intensifies","description":"Manchester United are considering a January move for England striker Ivan Toney."},"transfer_rumour"),
      ({"title":"Forest latest: Norwich loan offer for goalkeeper turned down","description":"Norwich's loan offer for the goalkeeper has been turned down."},"transfer_news"),
      ({"title":"Norwich loan offer for goalkeeper turned down","description":"The club's loan offer for the goalkeeper has been rejected."},"transfer_news"),
      ({"title":"Goalkeeper loan bid rejected","description":"A loan bid for the goalkeeper was turned down."},"transfer_news"),
      ({"title":"Sam Kerr set to rejoin Chelsea","description":"Sam Kerr is reportedly set to return to Chelsea."},"transfer_rumour"),
      ({"title":"Man City put five past Everton","description":"Manchester City beat Everton 5-0."},"match_result"),
      ({"title":"Emery praises Villa spirit after Chelsea win","description":"Unai Emery praised the players."},"football_news_analysis"),
      ({"title":"Premier League fixtures and predictions","description":"Preview and predictions."},"preview_prediction"),
      ({"title":"Arsenal's clashes with Man Utd and Liverpool among games live on Sky in February","description":"Games will be shown live on Sky."},"fixture_broadcast"),
      ({"title":"Arsenal U21 and Crystal Palace U21 knocked out","description":"Both teams are eliminated."},"match_result"),
      ({"title":"Rogers joins Bellingham in receiving council's highest honour","description":"Dudley Borough Council awards its highest honour to Halesowen-born footballer Morgan Rogers."},"player_award"),
      ({"title":"Sunderland's Brobbey suffers significant injury setback","description":"Brian Brobbey has suffered a significant new injury that will delay his return."},"injury_update"),
      ({"title":"Spurs make WSL strides as Man Utd seek forward power","description":"Tottenham have taken big strides as they close in the top three despite defeat when they met on Sunday."},"football_news_analysis"),
      ({"title":"Man City put five past Everton to keep pressure on leaders Chelsea","description":"Manchester City produce a 5-1 win over Everton in the WSL."},"match_result"),
      ({"title":"Chelsea announce Sam Kerr contract extension","description":"Chelsea confirm Sam Kerr has signed a new contract."},"confirmed_transfer"),
      ({"title":"Oxford given January transfer fee restriction","description":"Oxford United cannot pay fees for new signings in January."},"club_financial_news"),
    ]
    for story,expected in tests:
        actual=classify(story); assert actual==expected,(story["title"],actual,expected)
    assert not football({"title":"Van Veen breezes through after Anderson, Van Barneveld roll back the years","description":"Darts championship"})
    a={"title":"Man Utd consider move for England striker Ivan Toney","description":"Manchester United are considering a move for Ivan Toney.","link":"https://a.test/1"}
    b={"title":"Papers: Ivan Toney a target for Man Utd","description":"Manchester United are considering Ivan Toney.","link":"https://b.test/2"}
    assert is_duplicate(a,b)
    pack=content_pack({"title":"Chelsea beat Arsenal 2-1","description":"Chelsea beat Arsenal in the cup.","source":"BBC Sport","link":"https://example.com"})
    assert len(pack["segments"])==3 and pack["category"]=="match_result"
    award_pack=content_pack({"title":"Rogers receives council honour","description":"Council awards Morgan Rogers.","source":"BBC","link":"https://example.com"})
    injury_pack=content_pack({"title":"Brobbey suffers injury setback","description":"Brian Brobbey is injured.","source":"BBC","link":"https://example.com"})
    assert "Transfer" not in award_pack["segments"][0]["voiceover"]
    assert "Injury update" in injury_pack["segments"][0]["voiceover"]
    assert is_duplicate(
        {"title":"'Right place for me' - winger Gassama extends Rangers stay",
         "description":"Djeidi Gassama signs a new contract with Rangers.","link":"https://bbc.test/gassama"},
        {"title":"Scot Prem latest: Gassama signs new long-term Rangers deal",
         "description":"","link":"https://sky.test/gassama"})
    assert is_editorial_noise({"title":"Take the Sky Sports football Christmas quiz!","description":"Test your knowledge."})
    assert is_editorial_noise({"title":"Premier League cult heroes - tell us your stories","description":"Remembered 10 great players."})
    assert is_editorial_noise({"title":"All done deals from September-December 2026","description":"Signings and departures across the leagues."})
    assert is_editorial_noise({"title":"Life as a Wag in the transfer window","description":"A feature about footballers' families."})
    assert classify({"title":"All done deals from September-December 2026","description":"Signings and departures in the transfer window."}) == "football_news_analysis"
    assert classify({"title":"Oxford given January transfer fee restriction","description":"Oxford United cannot pay fees for new signings in January."}) == "club_financial_news"
    assert classify({"title":"Arsenal had more than 20 players on shortlist to capitalise on title win","description":"Arsenal want to strengthen their squad this summer."}) == "football_news_analysis"
    assert classify({"title":"Life as a Wag in the transfer window","description":"What is life like for footballers' families during the transfer window?"}) == "football_news_analysis"
    filtered = select([
        {"title":"Take the Sky Sports football Christmas quiz!","description":"Premier League quiz","source":"Sky Sports","published_ts":datetime.now(timezone.utc).timestamp()},
        {"title":"Chelsea re-sign Australia striker Sam Kerr","description":"Chelsea confirm the deal.","source":"BBC Sport","published_ts":datetime.now(timezone.utc).timestamp()-60},
    ])
    assert len(filtered)==1 and classify(filtered[0])=="confirmed_transfer"
    # Freshness filter regression: old feed backlog must not displace current items.
    recent = {"title":"Chelsea beat Arsenal 2-1","description":"Chelsea beat Arsenal.","source":"BBC Sport","published_ts":datetime.now(timezone.utc).timestamp()}
    stale = {"title":"Old transfer story: player joins Arsenal","description":"Arsenal sign a player.","source":"BBC Sport","published_ts":datetime.now(timezone.utc).timestamp()-45*86400}
    picked = select([recent, stale])
    assert len(picked)==1 and picked[0]["title"]==recent["title"]
    print(f"[OK] {len(tests)+15} self-tests passed")
def main():
    self_test(); raw=[]
    for source,url in FEEDS.items(): raw.extend(fetch(source,url))
    unique=dedupe(raw); stories=select(unique); packs=[content_pack(s) for s in stories]
    write_outputs(stories,packs,len(raw),len(unique))
    print(f"[DONE] V{VERSION}: {len(raw)} raw, {len(unique)} unique, {len(stories)} selected.")
    return 0
if __name__=="__main__": raise SystemExit(main())
