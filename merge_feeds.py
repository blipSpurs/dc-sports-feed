#!/usr/bin/env python3
"""Merge several news feeds into one RSS feed for a DAKboard RSS block.

What it does, every time it runs:
  * downloads each feed listed in FEEDS below
  * keeps only stories posted within the last MAX_AGE_HOURS
  * keeps at most MAX_PER_FEED stories from each feed
  * removes duplicate stories
  * sorts everything newest first
  * keeps each story's headline, link, posting time, source name and
    short summary (subheading) -- and leaves out every picture
  * writes the result to docs/feed.xml

It uses only what comes with Python, so nothing needs to be installed.
"""

import datetime as dt
import email.utils
import gzip
import html
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from os import environ
from pathlib import Path
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------------------
# SETTINGS -- the only part you should need to change
# ---------------------------------------------------------------------------

# "name" is the source shown with each story. "url" is the feed address.
# Optional: "keywords": ["Wizards", "Washington"] keeps only stories whose
# headline or summary mentions one of those words (handy for team feeds
# that also carry league-wide stories). Leave it out to keep everything.
FEEDS = [
    {"name": "Washington Sun", "url": "https://www.washingtonsun.com/sports.rss"},
    {"name": "The Athletic", "url": "https://www.nytimes.com/athletic/rss/nba/wizards/"},
    {"name": "The Athletic", "url": "https://www.nytimes.com/athletic/rss/nhl/capitals/"},
    {"name": "The Athletic", "url": "https://www.nytimes.com/athletic/rss/nfl/commanders/"},
    {"name": "The Athletic", "url": "https://www.nytimes.com/athletic/rss/mlb/nationals/"},
    {"name": "The Athletic", "url": "https://www.nytimes.com/athletic/rss/football/dcunited/"},
]

MAX_AGE_HOURS = 41          # drop stories older than this
MAX_PER_FEED = 15           # most stories taken from any one feed
MAX_TOTAL = 90              # most stories in the combined feed (6 feeds x 15)
SUMMARY_MAX_CHARS = 400     # longer summaries are cut at a word break

# Put "Source · posting time —" at the start of each summary, so DAKboard
# always shows them even if it labels every story with the combined feed's
# name. Set to False if DAKboard's own "Show Source & Timestamp" is enough.
ADD_SOURCE_AND_TIME_TO_SUMMARY = True
TIME_ZONE = "America/New_York"

FEED_TITLE = "DC Sports"
FEED_DESCRIPTION = f"Washington, D.C. sports stories from the last {MAX_AGE_HOURS} hours"
OUTPUT_FILE = Path("docs/feed.xml")

# ---------------------------------------------------------------------------
# Nothing below needs changing.
# ---------------------------------------------------------------------------

USER_AGENT = "Mozilla/5.0 (compatible; dc-sports-feed/1.0; personal DAKboard feed)"
MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024
DATE_TAGS = ("pubDate", "published", "updated", "date", "issued", "modified")
SUMMARY_TAGS = ("description", "summary")
FULL_TEXT_TAGS = ("encoded", "content")


def local_name(tag):
    """'{namespace}name' -> 'name'."""
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def download(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
        if len(data) > MAX_DOWNLOAD_BYTES:
            raise ValueError("feed is larger than 10 MB")
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            data = gzip.decompress(data)
    return data


def parse_date(text):
    """Read RSS (RFC 822) or Atom (ISO 8601) dates; returns UTC or None."""
    if not text:
        return None
    text = text.strip()
    parsed = None
    try:
        parsed = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        try:
            parsed = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def clean_text(raw, limit=None):
    """Turn feed text (which may hold HTML) into short plain text, no images."""
    if not raw:
        return ""
    text = re.sub(r"(?is)<(script|style|figure|figcaption|picture|video|iframe)\b.*?</\1\s*>", " ", raw)
    text = re.sub(r"(?s)<[^>]*>", " ", text)          # drops <img>, links, etc.
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if limit and len(text) > limit:
        cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.-–—")
        text = cut + "…"
    return text


def element_text(element):
    return "".join(element.itertext()).strip() if element is not None else ""


def item_link(item):
    """RSS <link>text</link> or Atom <link href="..."/>."""
    fallback = ""
    for child in item:
        if local_name(child.tag) != "link":
            continue
        href = child.get("href")
        if href:
            if child.get("rel", "alternate") == "alternate":
                return href.strip()
            fallback = fallback or href.strip()
        elif (child.text or "").strip():
            return child.text.strip()
    return fallback


def read_feed(xml_bytes, feed):
    """Return a list of story dicts from one RSS or Atom document."""
    if xml_bytes.startswith(b"\xef\xbb\xbf"):
        xml_bytes = xml_bytes[3:]
    xml_bytes = xml_bytes.lstrip()
    if b"<!ENTITY" in xml_bytes[:5000]:
        raise ValueError("feed declares XML entities; skipped for safety")
    root = ET.fromstring(xml_bytes)

    stories = []
    for item in root.iter():
        if local_name(item.tag) not in ("item", "entry"):
            continue
        children = {}
        for child in item:
            children.setdefault(local_name(child.tag), child)

        title = clean_text(element_text(children.get("title")))
        link = item_link(item)
        guid = element_text(children.get("guid")) or element_text(children.get("id"))
        if not link and guid.startswith("http"):
            link = guid

        posted = None
        for tag in DATE_TAGS:
            posted = parse_date(element_text(children.get(tag)))
            if posted:
                break

        summary = ""
        for tag in SUMMARY_TAGS + FULL_TEXT_TAGS:
            summary = clean_text(element_text(children.get(tag)), SUMMARY_MAX_CHARS)
            if summary:
                break

        if title and link:
            stories.append({
                "title": title,
                "link": link,
                "posted": posted,
                "summary": summary,
                "source": feed["name"],
                "source_url": feed["url"],
            })
    return stories


def story_key(story):
    link = re.sub(r"[?#].*$", "", story["link"]).rstrip("/").lower()
    return link or story["title"].lower()


def matches_keywords(story, keywords):
    if not keywords:
        return True
    haystack = f"{story['title']} {story['summary']}".lower()
    return any(word.lower() in haystack for word in keywords)


def friendly_time(moment):
    local = moment.astimezone(ZoneInfo(TIME_ZONE))
    hour = local.hour % 12 or 12
    return f"{local:%a} {hour}:{local:%M} {local:%p}"          # e.g. "Sat 8:23 AM"


def site_link():
    repo = environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        return f"https://{owner.lower()}.github.io/{name}/feed.xml"
    return "https://github.com/"


def build_rss(stories, now):
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    for tag, value in (
        ("title", FEED_TITLE),
        ("link", site_link()),
        ("description", FEED_DESCRIPTION),
        ("language", "en-us"),
        ("lastBuildDate", email.utils.format_datetime(now, usegmt=True)),
        ("ttl", "30"),
        ("generator", "dc-sports-feed"),
    ):
        ET.SubElement(channel, tag).text = value

    for story in stories:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = story["title"]
        ET.SubElement(item, "link").text = story["link"]
        ET.SubElement(item, "guid", {"isPermaLink": "true"}).text = story["link"]
        ET.SubElement(item, "pubDate").text = email.utils.format_datetime(story["posted"], usegmt=True)
        summary = story["summary"]
        if ADD_SOURCE_AND_TIME_TO_SUMMARY:
            label = f"{story['source']} · {friendly_time(story['posted'])}"
            summary = f"{label} — {summary}" if summary else label
        ET.SubElement(item, "description").text = summary
        ET.SubElement(item, "source", {"url": story["source_url"]}).text = story["source"]

    ET.indent(rss, space="  ")
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="utf-8") + b"\n"


def main():
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    oldest_allowed = now - dt.timedelta(hours=MAX_AGE_HOURS)
    newest_allowed = now + dt.timedelta(hours=1)   # ignore oddly future-dated posts

    collected, failures = [], 0
    for feed in FEEDS:
        try:
            stories = read_feed(download(feed["url"]), feed)
        except (urllib.error.URLError, ET.ParseError, ValueError, OSError) as problem:
            failures += 1
            print(f"WARNING: could not read {feed['url']}: {problem}")
            continue
        recent = [
            s for s in stories
            if s["posted"] and oldest_allowed <= s["posted"] <= newest_allowed
            and matches_keywords(s, feed.get("keywords"))
        ]
        recent.sort(key=lambda s: s["posted"], reverse=True)
        kept = recent[:MAX_PER_FEED]
        print(f"{feed['url']}: {len(stories)} stories, {len(recent)} recent, kept {len(kept)}")
        collected.extend(kept)

    if failures == len(FEEDS):
        print("ERROR: no feed could be read, so the existing feed.xml was left unchanged.")
        return 1

    collected.sort(key=lambda s: s["posted"], reverse=True)
    seen, merged = set(), []
    for story in collected:
        key = story_key(story)
        if key not in seen:
            seen.add(key)
            merged.append(story)
    merged = merged[:MAX_TOTAL]

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    (OUTPUT_FILE.parent / ".nojekyll").touch()
    temp = OUTPUT_FILE.with_suffix(".tmp")
    temp.write_bytes(build_rss(merged, now))
    temp.replace(OUTPUT_FILE)
    print(f"Wrote {len(merged)} stories to {OUTPUT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
