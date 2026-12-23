"""Hämtar nyheter (varje körning) och kurser (en gång per börsdag) till mappen site/.

Ingen AI används. Kurserna får enligt kurstjänstens villkor bara användas privat,
så de krypteras med lösenordet i hemligheten APP_PASSWORD innan de läggs ut.
"""
import base64, datetime as dt, email.utils, json, os, re, sys, time
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

FEEDS = [("Cision", "https://news.cision.com/se/ListItems?format=rss"),
         ("Realtid", "http://realtid.se/rss/senaste")]
MAX_COMPANIES = 20            # gratisplanen ger 20 anrop per dag, ett per bolag
OUT = "site"
TAGS = [("rapport", r"delårsrapport|kvartalsrapport|bokslut|årsredovisning|halvårsrapport|interim report|year-end|quarter"),
        ("vinstvarning", r"vinstvarn|profit warning|nedskrivning"),
        ("emission", r"emission|teckningsoption|rights issue|units\b"),
        ("förvärv", r"förvärv|acqui|uppköp|budpliktsbud|offentligt bud"),
        ("order", r"\border|avtal|kontrakt|contract|agreement"),
        ("ledning", r"\bvd\b|\bceo\b|styrelse|\bcfo\b|finanschef"),
        ("utdelning", r"utdelning|dividend|återköp|buyback|repurchase")]


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "borskoll (personal news reader)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def previous(name):
    """Förra körningens fil från den publicerade sidan. Saknas den är det första körningen."""
    base = os.environ.get("SITE_URL", "").rstrip("/")
    if not base:
        return None
    try:
        return json.loads(get(f"{base}/{name}?t={int(time.time())}"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise                 # hellre en misslyckad körning än tappad historik


def match(item, companies):
    slug = re.search(r"cision\.com/[a-z]{2}/([^/]+)/", item["link"])
    for c in companies:
        if slug:
            if slug[1] in c["slugs"]:
                return c["ticker"]
        elif any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", item["title"]) for w in c["words"]):
            return c["ticker"]
    return None


def parse(xml, source, companies):
    out = []
    for el in ET.fromstring(xml).iter("item"):
        title = " ".join((el.findtext("title") or "").split())
        link = (el.findtext("link") or "").strip()
        try:
            when = email.utils.parsedate_to_datetime(el.findtext("pubDate"))
            when = when.replace(tzinfo=when.tzinfo or dt.timezone.utc).astimezone(dt.timezone.utc)
        except (TypeError, ValueError):
            continue
        if not title or not link.startswith(("https://", "http://")):
            continue
        it = {"title": title[:300], "link": link, "at": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": source}
        who = re.search(r"cision\.com/[a-z]{2}/([^/]+)/", link)
        if who:
            it["who"] = who[1].replace("-", " ")
        it["t"] = match(it, companies)
        it["tag"] = next((t for t, r in TAGS if re.search(r, title, re.I)), None)
        out.append(it)
    return out


def news(old, companies, now):
    items = {i["link"]: i for i in (old or {}).get("items", [])}
    status = {}
    for source, url in FEEDS:
        try:
            found = parse(get(url), source, companies)
            status[source] = len(found)
            for i in found:
                items[i["link"]] = i
        except Exception as e:            # en trasig källa ska inte stoppa de andra
            status[source] = None
            print(f"{source}: kunde inte läsas ({type(e).__name__})", file=sys.stderr)
    for i in items.values():
        i["t"] = match(i, companies)      # listan kan ha ändrats
    day = lambda n: (now - dt.timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%SZ")
    keep = [i for i in items.values() if i["at"] >= (day(30) if i["t"] else day(7))]
    keep.sort(key=lambda i: i["at"], reverse=True)
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "sources": status, "items": keep[:3000]}


def prices_due(meta, now):
    """Sant om börsen stängt en vardag efter senaste försöket."""
    local = now.astimezone(ZoneInfo("Europe/Stockholm"))
    close = local.replace(hour=19, minute=0, second=0, microsecond=0)
    if close > local:
        close -= dt.timedelta(days=1)
    while close.weekday() > 4:
        close -= dt.timedelta(days=1)
    return (meta or {}).get("tried", "") < close.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_prices(companies, key, now):
    series, start = {}, (now - dt.timedelta(days=364)).date()
    for c in companies[:MAX_COMPANIES]:
        q = urllib.parse.urlencode({"api_token": key, "fmt": "json", "from": start})
        try:
            rows = json.loads(get(f"https://eodhd.com/api/eod/{urllib.parse.quote(c['ticker'])}?{q}"))
            rows = [r for r in rows if r.get("close") and r.get("date")]
            if len(rows) > 60:
                series[c["ticker"]] = {"d": [r["date"] for r in rows],
                                       "c": [round(r.get("adjusted_close") or r["close"], 4) for r in rows],
                                       "v": [int(r.get("volume") or 0) for r in rows]}
        except Exception as e:            # skriv aldrig ut adressen, den innehåller nyckeln
            print(f"{c['ticker']}: inga kurser ({type(e).__name__} {getattr(e, 'code', '')})", file=sys.stderr)
        time.sleep(3.2)                   # högst 20 anrop per minut
    return series


def lock(data, password):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv, rounds = os.urandom(16), os.urandom(12), 600_000
    key = PBKDF2HMAC(hashes.SHA256(), 32, salt, rounds).derive(password.encode())
    b = lambda x: base64.b64encode(x).decode()
    return {"salt": b(salt), "iv": b(iv), "rounds": rounds, "data": b(AESGCM(key).encrypt(iv, json.dumps(data).encode(), None))}


def main():
    now = dt.datetime.now(dt.timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    companies = json.load(open("companies.json", encoding="utf-8"))
    save = lambda name, x: json.dump(x, open(f"{OUT}/{name}", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    save("news.json", news(previous("news.json"), companies, now))
    save("companies.json", [{"name": c["name"], "ticker": c["ticker"]} for c in companies[:MAX_COMPANIES]])
    key, password = os.environ.get("EODHD_KEY", ""), os.environ.get("APP_PASSWORD", "")
    meta, locked = previous("meta.json") or {}, previous("prices.json")
    if key and len(password) < 10:
        print("::warning::APP_PASSWORD saknas eller är kortare än 10 tecken. Inga kurser läggs ut.")
    elif key and (prices_due(meta, now) or os.environ.get("FORCE_PRICES") == "true"):
        series = fetch_prices(companies, key, now)
        meta["tried"] = stamp
        if series:
            locked, meta["prices"], meta["count"] = lock({"at": stamp, "series": series}, password), stamp, len(series)
    save("meta.json", meta)
    if locked:
        save("prices.json", locked)


if __name__ == "__main__":
    main()
