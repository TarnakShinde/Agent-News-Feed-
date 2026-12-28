#!/usr/bin/env python3
"""Fetch and curate daily Technology, AI, IT & Cloud, Cybersecurity, Hardware,
and Policy news from free public RSS/Atom feeds into news.json.

Zero third-party dependencies (Python standard library only).
Optionally uses GEMINI_API_KEY (free tier) to polish summaries and takeaways.
"""

from __future__ import annotations

import email.utils
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_PATH = ROOT / "news.json"
MAX_STORIES = int(os.getenv("MAX_STORIES", "15"))
LOOKBACK_HOURS = int(os.getenv("LOOKBACK_HOURS", "72"))
USER_AGENT = "TechPulseDailyBot/1.0 (+https://github.com/pages)"

FEEDS: list[dict[str, str]] = [
    {"name": "TechCrunch AI", "url": "https://techcrunch.com/category/artificial-intelligence/feed/", "category": "AI"},
    {"name": "OpenAI News", "url": "https://openai.com/news/rss.xml", "category": "AI"},
    {"name": "MIT Tech Review", "url": "https://www.technologyreview.com/topic/artificial-intelligence/feed/", "category": "AI"},
    {"name": "InfoQ", "url": "https://feed.infoq.com/", "category": "IT & Cloud"},
    {"name": "The Register", "url": "https://www.theregister.com/headlines.atom", "category": "IT & Cloud"},
    {"name": "AWS News", "url": "https://aws.amazon.com/about-aws/whats-new/recent/feed/", "category": "IT & Cloud"},
    {"name": "BleepingComputer", "url": "https://www.bleepingcomputer.com/feed/", "category": "Cybersecurity"},
    {"name": "The Hacker News", "url": "https://feeds.feedburner.com/TheHackersNews", "category": "Cybersecurity"},
    {"name": "Tom's Hardware", "url": "https://www.tomshardware.com/feeds/all", "category": "Hardware"},
    {"name": "Ars Technica", "url": "https://feeds.arstechnica.com/arstechnica/technology-lab", "category": "Tech"},
    {"name": "The Verge", "url": "https://www.theverge.com/rss/index.xml", "category": "Tech"},
    {"name": "ET Tech", "url": "https://economictimes.indiatimes.com/tech/rssfeeds/13357270.cms", "category": "Tech"},
    {"name": "EFF Updates", "url": "https://www.eff.org/rss/updates.xml", "category": "Policy"},
]

CATEGORY_ORDER = ["AI", "Cybersecurity", "IT & Cloud", "Hardware", "Policy", "Tech"]

KEYWORD_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Cybersecurity", ("cyber", "ransomware", "breach", "cve-", "zero-day", "malware", "phishing", "hack", "vulnerability", "exploit", "infosec", "ddos")),
    ("AI", ("artificial intelligence", " llm", "gpt-", "claude", "gemini", "openai", "anthropic", "deepmind", "neural", "generative ai", "ai agent", "ai model", "diffusion", "copilot", " mistral", "qwen", "llama ")),
    ("Hardware", ("gpu", "chip", "semiconductor", "nvidia", "intel", "amd", "tsmc", "silicon", "processor", "npu", "laptop", "smartphone", "macbook", "iphone", "robot")),
    ("IT & Cloud", ("aws", "azure", "google cloud", "kubernetes", "docker", "devops", "cloud", "database", "ebs", "terraform", "rust", "linux", "saas", "server", "outage", "api")),
    ("Policy", ("regulation", "antitrust", "lawsuit", "court", "ban ", "privacy law", "audit", "bill ", "parliament", "congress", "eu ", "gdpr", "meity", "rbi ", "sebi ", "copyright")),
]

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return WS_RE.sub(" ", text).strip()


def truncate(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{cut}..."


def parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    iso = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def local_tag(elem: ET.Element) -> str:
    return elem.tag.split("}", 1)[-1].lower()


def child_text(parent: ET.Element, *names: str) -> str:
    for child in parent:
        if local_tag(child) in names:
            if child.text and child.text.strip():
                return child.text.strip()
            # Handle Atom <content> or nested text
            joined = "".join(child.itertext()).strip()
            if joined:
                return joined
    return ""


def child_link(parent: ET.Element) -> str:
    for child in parent:
        if local_tag(child) == "link":
            href = child.attrib.get("href", "").strip()
            rel = child.attrib.get("rel", "alternate").strip()
            if href and rel in ("alternate", ""):
                return href
            if child.text and child.text.strip().startswith(("http://", "https://")):
                return child.text.strip()
    # Fallback: any link with href
    for child in parent:
        if local_tag(child) == "link":
            href = child.attrib.get("href", "").strip()
            if href.startswith(("http://", "https://")):
                return href
    return ""


def classify(title: str, summary: str, default: str) -> str:
    haystack = f" {title} {summary} ".lower()
    for category, terms in KEYWORD_RULES:
        if any(t in haystack for t in terms):
            return category
    return default


def make_bullets(title: str, full_text: str, source: str, pub_dt: datetime | None) -> list[str]:
    sentences = [s.strip() for s in SENT_SPLIT_RE.split(full_text) if len(s.strip()) >= 35]
    # Skip sentences that merely repeat the headline
    title_norm = re.sub(r"\W+", "", title.lower())[:40]
    cleaned: list[str] = []
    for s in sentences:
        s_norm = re.sub(r"\W+", "", s.lower())[:40]
        if s_norm and s_norm == title_norm:
            continue
        cleaned.append(truncate(s, 130))
        if len(cleaned) == 2:
            break
    if not cleaned:
        age = pub_dt.strftime("%b %d, %Y") if pub_dt else "Latest"
        return [f"Reported by {source} ({age}).", "Open the full article via Read source for complete details."]
    if len(cleaned) == 1:
        cleaned.append(f"Full technical details and context available from {source}.")
    return cleaned


def parse_feed_xml(xml_bytes: bytes, feed_name: str, default_category: str) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_bytes)
    items: list[dict[str, Any]] = []
    entries = [el for el in root.iter() if local_tag(el) in ("item", "entry")]

    for entry in entries[:15]:
        title = strip_html(child_text(entry, "title"))
        url = child_link(entry)
        if not title or not url.startswith(("http://", "https://")):
            continue

        raw_desc = (
            child_text(entry, "description", "summary")
            or child_text(entry, "encoded", "content")
        )
        full_text = strip_html(raw_desc)
        # Drop trailing boilerplate like "The post ... appeared first on ..."
        full_text = re.sub(r"\s*The post .*? appeared first on .*$", "", full_text, flags=re.I).strip()
        summary = truncate(full_text, 230) if full_text else f"Coverage from {feed_name}."

        raw_date = child_text(entry, "pubdate", "published", "updated", "date")
        pub_dt = parse_date(raw_date)
        category = classify(title, summary, default_category)
        story_id = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]

        items.append({
            "id": story_id,
            "category": category,
            "title": truncate(title, 120),
            "summary": summary,
            "bullets": make_bullets(title, full_text, feed_name, pub_dt),
            "metric": feed_name,
            "source": feed_name,
            "date": pub_dt.strftime("%b %d, %Y") if pub_dt else datetime.now(timezone.utc).strftime("%b %d, %Y"),
            "url": url,
            "_ts": pub_dt.timestamp() if pub_dt else 0.0,
        })
    return items


def fetch_feed(feed: dict[str, str]) -> list[dict[str, Any]]:
    req = urllib.request.Request(
        feed["url"],
        headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = resp.read(2_000_000)
    return parse_feed_xml(data, feed["name"], feed["category"])


def deduplicate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in sorted(items, key=lambda x: x["_ts"], reverse=True):
        norm_url = item["url"].split("?", 1)[0].rstrip("/").lower()
        norm_title = re.sub(r"[^a-z0-9]+", "", item["title"].lower())[:52]
        if norm_url in seen_urls or (len(norm_title) > 15 and norm_title in seen_titles):
            continue
        seen_urls.add(norm_url)
        seen_titles.add(norm_title)
        out.append(item)
    return out


def select_balanced(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        buckets[item["category"]].append(item)

    chosen: list[dict[str, Any]] = []
    # Round-robin across categories so every morning deck has strong variety
    while len(chosen) < limit:
        added_any = False
        for cat in CATEGORY_ORDER:
            if buckets[cat] and len(chosen) < limit:
                chosen.append(buckets[cat].pop(0))
                added_any = True
        if not added_any:
            break
    return chosen


def summarize_with_gemini(stories: list[dict[str, Any]], api_key: str) -> list[dict[str, Any]]:
    """Optional free-tier Gemini polish. Silently falls back if anything fails."""
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    compact = [
        {"id": s["id"], "category": s["category"], "title": s["title"], "source": s["source"], "raw_summary": s["summary"]}
        for s in stories
    ]
    prompt = (
        "You are a crisp morning tech news editor. Rewrite each story below into JSON with the exact same `id` values. "
        "Do NOT invent any facts, numbers, or claims not present in `title` or `raw_summary`. "
        "Return a JSON array where every object has keys: "
        "`id` (string), `title` (<=90 chars), `summary` (2 clear sentences, <=220 chars), "
        "`bullets` (array of 2 concise key-takeaway strings, each <=110 chars), "
        "`metric` (short 2-4 word stat or tag, <=22 chars, grounded in the text or source name).\n\n"
        + json.dumps(compact, ensure_ascii=False)
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    text = body["candidates"][0]["content"]["parts"][0]["text"]
    polished = json.loads(text)
    by_id = {p["id"]: p for p in polished if isinstance(p, dict) and "id" in p}

    for s in stories:
        p = by_id.get(s["id"])
        if not p:
            continue
        if isinstance(p.get("title"), str) and p["title"].strip():
            s["title"] = truncate(p["title"].strip(), 120)
        if isinstance(p.get("summary"), str) and p["summary"].strip():
            s["summary"] = truncate(p["summary"].strip(), 260)
        if isinstance(p.get("bullets"), list) and len(p["bullets"]) >= 1:
            s["bullets"] = [truncate(str(b).strip(), 135) for b in p["bullets"][:2] if str(b).strip()]
        if isinstance(p.get("metric"), str) and p["metric"].strip():
            s["metric"] = truncate(p["metric"].strip(), 28)
    return stories


def main() -> int:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=LOOKBACK_HOURS)

    all_items: list[dict[str, Any]] = []
    ok_feeds = 0
    for feed in FEEDS:
        try:
            fetched = fetch_feed(feed)
            all_items.extend(fetched)
            ok_feeds += 1
            print(f"[ok] {feed['name']}: {len(fetched)} items")
        except (urllib.error.URLError, ET.ParseError, TimeoutError, ValueError) as exc:
            print(f"[warn] {feed['name']} skipped: {exc}", file=sys.stderr)

    deduped = deduplicate(all_items)
    recent = [i for i in deduped if i["_ts"] >= cutoff.timestamp()]
    pool = recent if len(recent) >= 6 else deduped
    selected = select_balanced(pool, MAX_STORIES)

    if not selected:
        print("[error] No stories fetched; keeping existing news.json unchanged.", file=sys.stderr)
        return 1 if not OUTPUT_PATH.exists() else 0

    source_mode = "rss"
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            selected = summarize_with_gemini(selected, api_key)
            source_mode = "rss+gemini"
            print("[ok] Polished summaries with Gemini API")
        except Exception as exc:
            print(f"[warn] Gemini polish failed, using RSS summaries: {exc}", file=sys.stderr)

    # Strip internal timestamp key
    clean_stories = [{k: v for k, v in s.items() if not k.startswith("_")} for s in selected]

    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = now.astimezone(ist)
    output = {
        "updated_at": now.isoformat(),
        "display_date": now_ist.strftime("%b %d, %Y"),
        "schedule_label": "Daily at 9:30 AM IST",
        "source_mode": source_mode,
        "feeds_ok": ok_feeds,
        "stories": clean_stories,
    }
    OUTPUT_PATH.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[done] Wrote {len(clean_stories)} stories from {ok_feeds}/{len(FEEDS)} feeds -> {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
