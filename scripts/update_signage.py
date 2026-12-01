#!/usr/bin/env python3
"""Fetch BYU's digital signage carousel for the faculty dashboard."""
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

PAGE = "https://math.byu.edu/math-digital-signage-v2"
OUTPUT = Path(__file__).resolve().parent.parent / "signage.json"


class CarouselParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.slide_depth = None
        self.title_depth = None
        self.current = None
        self.slides = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "div":
            self.depth += 1
            if "DigitalSignageCarouselSlide" in classes:
                if self.current is not None:
                    raise ValueError("Nested carousel slides")
                self.slide_depth = self.depth
                self.current = {"title": "", "url": ""}
            elif self.current is not None and "DigitalSignageCarouselSlide-title" in classes:
                self.title_depth = self.depth
        if tag == "img" and self.current is not None and not self.current["url"]:
            self.current["url"] = attrs.get("src") or attrs.get("data-flickity-lazyload-src", "")

    def handle_data(self, data):
        if self.title_depth is not None:
            self.current["title"] += data

    def handle_endtag(self, tag):
        if tag != "div":
            return
        if self.title_depth == self.depth:
            self.title_depth = None
        if self.slide_depth == self.depth:
            title = " ".join(self.current["title"].split())
            title = re.sub(r"\.png$", "", title, flags=re.IGNORECASE)
            self.current["title"] = re.sub(r"\s*\(\d+\)$", "", title).strip()
            self.current["url"] = urljoin(PAGE, self.current["url"])
            if not self.current["title"] or urlparse(self.current["url"]).scheme not in ("http", "https") or self.current["url"] == PAGE:
                raise ValueError("Carousel slide is missing a title or image URL")
            self.slides.append(self.current)
            self.current = None
            self.slide_depth = None
        self.depth -= 1


def main():
    request = Request(PAGE, headers={"User-Agent": "FacultyDashboard-signage-updater/1.0"})
    with urlopen(request, timeout=30) as response:
        html = response.read().decode("utf-8")
    parser = CarouselParser()
    parser.feed(html)
    parser.close()
    if parser.current is not None or not parser.slides:
        raise ValueError("No complete carousel slides found; leaving signage.json unchanged")
    OUTPUT.write_text(json.dumps(parser.slides, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(parser.slides)} slides to {OUTPUT}")


if __name__ == "__main__":
    main()