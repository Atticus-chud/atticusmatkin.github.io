"""Run 'python update.py' after editing the site.

To add a post, copy posts/template.txt to a new name like posts/first-essay.html.
Edit its title, h1, time (YYYY-MM-DD), and paragraphs. Set data-section to
Bulletin, Academic, Personal, or Lists. Keep the filename for a stable URL.
For Bulletin posts, data-blurb sets the optional preview and data-pinned="true"
keeps the post above the stream. The body stays on the full post page.
"""

from dataclasses import dataclass
from datetime import date, datetime, timezone
from email.utils import format_datetime
from html import escape
from html.parser import HTMLParser
from itertools import groupby
from pathlib import Path
import re
from textwrap import indent
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
URL = "https://atticusmatkin.net/"
WRITING = ("Academic", "Personal")


@dataclass
class Post:
    path: str
    section: str
    published: date
    title: str
    summary: str
    pinned: bool

    @property
    def link(self):
        return f'<a href="{self.path}">{escape(self.title)}</a>'

    @property
    def when(self):
        return f'<time datetime="{self.published}">{self.published:%b %d, %Y}</time>'


class PostReader(HTMLParser):
    """Read the author's article, ignoring navigation and generated links."""

    def __init__(self):
        super().__init__()
        self.attrs = {}
        self.in_article = False
        self.field = None
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.attrs = dict(attrs)
            self.in_article = True
        if self.in_article and tag in ("h1", "time", "p") and tag not in self.fields:
            self.field = tag
            self.fields[tag] = ""

    def handle_data(self, data):
        if self.field:
            self.fields[self.field] += data

    def handle_endtag(self, tag):
        if tag == "article":
            self.in_article = False
        if tag == self.field:
            self.field = None


def read_post(path):
    if not re.fullmatch(r"[a-z0-9-]+\.html", path.name):
        raise ValueError(f"{path.name}: use lowercase letters, digits and hyphens")
    reader = PostReader()
    reader.feed(path.read_text(encoding="utf-8"))
    reader.close()
    section = reader.attrs.get("data-section")
    if section not in (*WRITING, "Bulletin", "Lists"):
        raise ValueError(f"{path.name}: check the article's data-section")
    pin = reader.attrs.get("data-pinned", "false")
    if pin not in ("true", "false"):
        raise ValueError(f'{path.name}: data-pinned must be "true" or "false"')
    fields = {key: " ".join(value.split()) for key, value in reader.fields.items()}
    if not all(fields.get(tag) for tag in ("h1", "time", "p")):
        raise ValueError(f"{path.name}: include an h1, time and opening paragraph")
    try:
        published = date.fromisoformat(fields["time"])
    except ValueError:
        raise ValueError(f"{path.name}: use YYYY-MM-DD inside <time>") from None
    summary = fields["p"]
    if section == "Bulletin":
        summary = (reader.attrs.get("data-blurb") or "").strip()
    return Post("posts/" + path.name, section, published, fields["h1"], summary, pin == "true")


def bulletin_list(pinned, stream, current=None):
    """Show previews on the indexes and just titles beside a selected post."""
    rows = []
    for heading, group in (("Pinned", pinned), ("Stream", stream)):
        if not group:
            continue
        if pinned:
            rows.append(f'<div class="group-label">{heading}</div>')
        for post in group:
            if current:
                active = ' aria-current="page"' if post == current else ""
                rows.append(f'<a href="../{post.path}"{active}>{escape(post.title)}</a>')
            else:
                blurb = f"\n  <p>{escape(post.summary)}</p>" if post.summary else ""
                rows.append(f"<article>\n  {post.when}\n  {post.link}{blurb}\n</article>")
    return "\n".join(rows)


def bulletin_links(pinned, stream, current):
    links = bulletin_list(pinned, stream, current)
    return ('<aside class="bulletin-links" aria-label="Bulletin posts">\n'
            '  <div class="bar"><h2><a href="../bulletin.html">Bulletin</a></h2></div>\n'
            f'{indent(links, "  ")}\n</aside>')


def listing(posts, archive=False):
    if not posts:
        return "<p>More to come.</p>"
    rows = ["<ul>"]
    for post in posts:
        label = f"<small>{post.section}</small>" if archive else ""
        rows.append(f"  <li><time>{post.published}</time>{post.link}{label}</li>")
    return "\n".join(rows + ["</ul>"])


def archive(posts):
    years = []
    for year, entries in groupby(posts, key=lambda p: p.published.year):
        links = listing(list(entries), archive=True)
        years.append(f"<section>\n  <h2>{year}</h2>\n{indent(links, '  ')}\n</section>")
    return "\n".join(years)


def rss(posts):
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = "Atticus Matkin"
    ET.SubElement(channel, "link").text = URL
    ET.SubElement(channel, "description").text = "Writing, lists and bulletin posts"
    for post in posts:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = post.title
        ET.SubElement(item, "link").text = URL + post.path
        ET.SubElement(item, "guid").text = URL + post.path
        ET.SubElement(item, "category").text = post.section
        if post.summary:
            ET.SubElement(item, "description").text = post.summary
        published = datetime.combine(post.published, datetime.min.time(), timezone.utc)
        ET.SubElement(item, "pubDate").text = format_datetime(published, usegmt=True)
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def fill(page, name, contents):
    # Only replace the marked part of each hand-edited page.
    start, end = f"<!-- {name} -->", f"<!-- /{name} -->"
    if page.count(start) != 1 or page.count(end) != 1 or page.index(start) > page.index(end):
        raise ValueError(f"Check the {name} comment markers")
    before, rest = page.split(start)
    after = rest.split(end)[1]
    spaces = before.rsplit("\n", 1)[-1]
    block = indent(contents, spaces) + "\n" if contents else ""
    return before + start + "\n" + block + spaces + end + after


def main():
    posts = [read_post(path) for path in sorted((ROOT / "posts").glob("*.html"))]
    posts.sort(key=lambda p: p.published, reverse=True)
    bulletins = [p for p in posts if p.section == "Bulletin"]
    pinned = [p for p in bulletins if p.pinned]
    stream = [p for p in bulletins if not p.pinned]
    today = date.today()
    sections = {
        "index.html": {"Bulletin": bulletin_list(pinned, stream[:5])},
        "bulletin.html": {"Bulletin": bulletin_list(pinned, stream)},
        "lists.html": {"Lists": listing([p for p in posts if p.section == "Lists"])},
        "writing.html": {name: listing([p for p in posts if p.section == name]) for name in WRITING},
        "archive.html": {"Archive": archive(posts) or "<p>More to come.</p>"},
        "colophon.html": {"updated": f'<p>Last updated <time datetime="{today}">{today:%B %d, %Y}</time></p>'},
    }
    for post in posts:
        links = bulletin_links(pinned, stream, post) if post.section == "Bulletin" else ""
        sections[post.path] = {"Bulletin links": links}

    output = {ROOT / "feed.xml": rss(posts)}
    for filename, blocks in sections.items():
        path = ROOT / filename
        page = path.read_text(encoding="utf-8")
        if "Bulletin links" in blocks and "<!-- Bulletin links -->" not in page:
            # Entries made from the original template still work as standalone pages.
            continue
        for name, content in blocks.items():
            page = fill(page, name, content)
        output[path] = page

    for path, text in output.items():
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8", newline="\n")
    print(f"Indexed {len(posts)} posts and updated feed.xml.")


if __name__ == "__main__":
    main()
