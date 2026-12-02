"""Industry news from publisher RSS/Atom feeds.

Only the headline, a short excerpt and the link are kept; readers click through
to the publisher for the article.
"""
import datetime as _dt
import email.utils
import html
import re
import xml.etree.ElementTree as ET

from . import net

ATOM = "{http://www.w3.org/2005/Atom}"
TAG_RE = re.compile(r"<[^>]+>")
FOOTER_RE = re.compile(r"The post .{0,300}? appeared first on .{0,120}?\.?\s*$", re.S)
WS_RE = re.compile(r"\s+")

# Words match at word starts, so "oil" does not match "foil" and "trade" is not used on its own
# (it would catch "trade show"). A trailing * marks a stem: "recycl*" matches recycling, recycled.
CATEGORIES = [
    ("Trade policy", ["tariff*", "duty", "duties", "anti-dumping", "antidumping", "countervailing", "sanction*",
                      "customs", "section 232", "section 301", "import ban*", "export ban*", "import licen*",
                      "export licen*", "import restriction*", "export restriction*", "trade polic*", "trade war",
                      "trade deal*", "trade agreement*", "trade remed*", "quota*", "embargo*", "basel convention"]),
    ("Feedstock costs", ["natural rubber", "synthetic rubber", "butadiene", "carbon black", "silica", "sbr",
                         "price*", "feedstock*", "latex", "crude", "oil"]),
    ("Sustainability", ["recycl*", "circular", "end-of-life", "elt*", "emission*", "sustainab*", "pyrolysis",
                        "reclaim*", "devulcan*", "eudr", "deforestation"]),
    ("Tire industry", ["tire*", "tyre*", "oem*", "plant", "plants", "factory", "factories", "retread*"]),
]

# Feeds marked "rubber_only" (general recycling news) keep only items that mention rubber or tires.
RUBBER_WORDS = ["rubber*", "tire*", "tyre*", "elastomer*", "carbon black", "sbr", "butadiene", "latex",
                "crumb", "devulcan*", "retread*", "elt*", "end-of-life tire*", "scrap tire*"]


def _pattern(words):
    parts = []
    for w in words:
        stem = w.endswith("*")
        body = re.escape(w.rstrip("*")).replace(r"\ ", r"\s+")
        parts.append(r"\b" + body + (r"" if stem else r"\b"))
    return re.compile("|".join(parts), re.I)


_CAT_RE = [(name, _pattern(words)) for name, words in CATEGORIES]
_RUBBER_RE = _pattern(RUBBER_WORDS)


def is_rubber(title, excerpt):
    return bool(_RUBBER_RE.search(f"{title} {excerpt}"))


def clean_text(raw, limit=240):
    text = html.unescape(TAG_RE.sub(" ", raw or ""))
    text = WS_RE.sub(" ", text).strip()
    text = FOOTER_RE.sub("", text).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(",;:-") + "…"
    return text


def categorize(title, excerpt):
    hay = f"{title} {excerpt}"
    for name, rx in _CAT_RE:
        if rx.search(hay):
            return name
    return "Industry"


def _date(raw):
    if not raw:
        return None
    raw = raw.strip()
    try:
        return email.utils.parsedate_to_datetime(raw).astimezone(_dt.timezone.utc).isoformat()[:19] + "Z"
    except (TypeError, ValueError):
        pass
    return raw[:19] + "Z" if len(raw) >= 19 and raw[4] == "-" else None


def parse_feed(xml_bytes, source, rubber_only=False):
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.iter("item"):  # RSS 2.0
        items.append({
            "title": clean_text(it.findtext("title"), 200),
            "url": (it.findtext("link") or "").strip(),
            "published": _date(it.findtext("pubDate")),
            "excerpt": clean_text(it.findtext("description")),
        })
    for it in root.iter(f"{ATOM}entry"):  # Atom
        link = it.find(f"{ATOM}link[@rel='alternate']")
        if link is None:
            link = it.find(f"{ATOM}link")
        items.append({
            "title": clean_text(it.findtext(f"{ATOM}title"), 200),
            "url": link.get("href", "").strip() if link is not None else "",
            "published": _date(it.findtext(f"{ATOM}published") or it.findtext(f"{ATOM}updated")),
            "excerpt": clean_text(it.findtext(f"{ATOM}summary") or it.findtext(f"{ATOM}content")),
        })
    out = []
    for item in items:
        if not item["title"] or not item["url"].startswith("http"):
            continue
        if rubber_only and not is_rubber(item["title"], item["excerpt"]):
            continue
        item["source"] = source
        item["category"] = categorize(item["title"], item["excerpt"])
        out.append(item)
    return out


def update(stored, feeds, keep=250):
    """Merge fresh items into the stored list, dedupe by link, newest first. Returns (items, errors)."""
    rubber_only = {f["name"] for f in feeds if f.get("rubber_only")}
    by_url = {}
    for i in stored or []:  # re-apply the current rules to stored items
        if i.get("source") in rubber_only and not is_rubber(i["title"], i.get("excerpt", "")):
            continue
        i["category"] = categorize(i["title"], i.get("excerpt", ""))
        by_url[i["url"]] = i
    errors = []
    for feed in feeds:
        try:
            for item in parse_feed(net.get(feed["url"], retries=2), feed["name"], feed.get("rubber_only", False)):
                by_url.setdefault(item["url"], item)
        except Exception as err:  # one broken feed must not stop the others
            errors.append(f"{feed['name']}: {err}")
    items = sorted(by_url.values(), key=lambda i: i.get("published") or "", reverse=True)
    return items[:keep], errors
