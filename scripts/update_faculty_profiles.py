#!/usr/bin/env python3
"""Update dashboard faculty website links from the BYU mathematics directory."""
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
DIRECTORY = "https://math.byu.edu/faculty"
CATEGORIES = {"Permanent Faculty", "Adjunct Faculty", "Visiting Faculty"}


class DirectoryParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.card_depth = None
        self.field_depth = None
        self.field = None
        self.card = None
        self.faculty = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "div":
            self.depth += 1
            if "ListVerticalImage-items-item" in classes:
                self.card_depth = self.depth
                self.card = {"name": "", "url": "", "category": ""}
            elif self.card is not None and "PromoVerticalImage-groups" in classes:
                self.field, self.field_depth = "category", self.depth
        if self.card is not None and tag == "h3" and "PromoVerticalImage-title" in classes:
            self.field = "name"
        if self.card is not None and tag == "a" and self.field == "name":
            self.card["url"] = urljoin(DIRECTORY, attrs.get("href", ""))

    def handle_data(self, data):
        if self.card is not None and self.field:
            self.card[self.field] += data

    def handle_endtag(self, tag):
        if tag == "h3" and self.field == "name":
            self.field = None
        if tag != "div":
            return
        if self.field == "category" and self.depth == self.field_depth:
            self.field = None
        if self.card_depth == self.depth:
            card = {key: " ".join(value.split()) for key, value in self.card.items()}
            if card["category"] in CATEGORIES:
                url = urlparse(card["url"])
                if not card["name"] or url.scheme != "https" or url.hostname != "math.byu.edu" or not url.path.startswith("/directory/"):
                    raise ValueError(f"Incomplete or unexpected faculty card: {card}")
                if card["name"] in self.faculty:
                    raise ValueError(f"Duplicate faculty name: {card['name']}")
                self.faculty[card["name"]] = {"Link to Website": card["url"]}
            self.card = None
            self.card_depth = None
        self.depth -= 1


class ProfileParser(HTMLParser):
    """Extract contact information from the profile's own content blocks."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.sections = {}
        self.image = ""
        self.email = ""
        self.office = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "div":
            self.depth += 1
            for section in ("EmployeePage-image", "EmployeePage-email", "EmployeePage-address"):
                if section in classes:
                    self.sections[section] = self.depth
        if tag == "img" and "EmployeePage-image" in self.sections and not self.image:
            self.image = attrs.get("src", "")
        if tag == "a" and "EmployeePage-email" in self.sections:
            href = attrs.get("href", "")
            if href.lower().startswith("mailto:") and not self.email:
                self.email = unquote(href[7:].split("?", 1)[0]).strip()

    def handle_data(self, data):
        if "EmployeePage-address" in self.sections:
            self.office.append(data)

    def handle_endtag(self, tag):
        if tag != "div":
            return
        for section, depth in list(self.sections.items()):
            if depth == self.depth:
                del self.sections[section]
        self.depth -= 1

    def details(self, page_url):
        image = urljoin(page_url, self.image) if self.image else ""
        parsed = urlparse(image)
        if parsed.hostname == "brightspotcdn.byu.edu":
            original = parse_qs(parsed.query).get("url", [""])[0]
            if urlparse(original).scheme == "https" and urlparse(original).hostname:
                image = original
        office = " ".join(" ".join(self.office).split())
        office = re.sub(r"^office\s*:\s*", "", office, flags=re.IGNORECASE)
        return {"Link to Picture": image, "Email": self.email, "Office Room": office}


def fetch_profile_details(url):
    request = Request(url, headers={"User-Agent": "FacultyDashboard profile exporter/1.0"})
    with urlopen(request, timeout=30) as response:
        html = response.read().decode("utf-8")
    parser = ProfileParser()
    parser.feed(html)
    parser.close()
    return parser.details(url)


def main():
    request = Request(DIRECTORY, headers={"User-Agent": "FacultyDashboard profile exporter/1.0"})
    with urlopen(request, timeout=30) as response:
        html = response.read().decode("utf-8")
    parser = DirectoryParser()
    parser.feed(html)
    parser.close()
    if parser.card is not None or not parser.faculty:
        raise ValueError("No complete faculty cards found; existing profiles were not changed")
    data_path = ROOT / "faculty.json"
    faculty = json.loads(data_path.read_text(encoding="utf-8"))
    if not isinstance(faculty, dict):
        raise ValueError("faculty.json must contain an object keyed by faculty name")
    added = updated = 0
    for name, source in parser.faculty.items():
        if name not in faculty:
            details = fetch_profile_details(source["Link to Website"])
            faculty[name] = {
                "Link to Picture": details["Link to Picture"],
                "Link to Website": source["Link to Website"],
                "Job Title": "",
                "Email": details["Email"],
                "Office Room": details["Office Room"],
                "Research": "",
                "Office Hours": {"Appointment Note": "", "Entries": []},
            }
            added += 1
        elif faculty[name].get("Link to Website") != source["Link to Website"]:
            faculty[name]["Link to Website"] = source["Link to Website"]
            updated += 1
    # Save changes, then reopen the file and sort every record by surname.
    data_path.write_text(json.dumps(faculty, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    faculty = json.loads(data_path.read_text(encoding="utf-8"))
    faculty = dict(sorted(faculty.items(), key=lambda item: (item[0].split()[-1].casefold(), item[0].casefold())))
    data_path.write_text(json.dumps(faculty, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (ROOT / "faculty-data.js").write_text(
        "window.FACULTY_DATA = " + json.dumps(faculty, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    print(f"Found {len(parser.faculty)} directory entries; added {added}, updated {updated} website links.")


if __name__ == "__main__":
    main()
