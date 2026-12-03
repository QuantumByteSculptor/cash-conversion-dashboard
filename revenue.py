"""Identify the tagged top line on a filing's inline XBRL income statement."""

import re
from html.parser import HTMLParser

INCOME_ANCHORS = {
    "us-gaap:grossprofit",
    "us-gaap:operatingincomeloss",
    "us-gaap:netincomeloss",
    "us-gaap:incomelossfromcontinuingoperationsbeforeincometaxesextraordinaryitemsnoncontrollinginterest",
    "ifrs-full:grossprofit",
    "ifrs-full:profitlossfromoperatingactivities",
    "ifrs-full:profitlossbeforetax",
    "ifrs-full:profitloss",
}
REVENUE_LABEL = re.compile(r"(?:total )?(?:net )?(?:revenues?|sales)(?: net)?")
INCOME_HEADING = re.compile(
    r"consolidated (?:(?:income|earnings) statements?|statements? of (?:income|operations|earnings|profit))"
    r"|(?<!comprehensive )\bin\s*c\s*ome sta\s*tements?\b(?=\s*(?:\(|$))"
)


def normalize_label(text: str) -> str:
    return " ".join(text.casefold().replace("\u200b", "").split()).strip(" $€£:").replace(", net", " net")


class IncomeStatementParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables = []
        self.table_stack = []
        self.preceding_text = ""

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.table_stack.append((self.preceding_text, []))
            self.preceding_text = ""
        elif self.table_stack:
            _, rows = self.table_stack[-1]
            if tag == "tr":
                rows.append(([], set()))
            elif rows and tag in {"td", "th"}:
                rows[-1][0].append([])
            elif rows and tag == "ix:nonfraction":
                name = dict(attrs).get("name")
                if name:
                    rows[-1][1].add(name.casefold())
        elif tag in {"div", "p", "br"}:
            self.preceding_text += " "

    def handle_data(self, data):
        if not self.table_stack:
            self.preceding_text = (self.preceding_text + data)[-500:]
        else:
            _, rows = self.table_stack[-1]
            if rows:
                cells, facts = rows[-1]
                if cells and not facts:
                    cells[-1].append(data)

    def handle_endtag(self, tag):
        if tag == "table" and self.table_stack:
            self.tables.append(self.table_stack.pop())


def verified_revenue_tag(document: str) -> str | None:
    """Require an unqualified top-line label before income subtotals on a named statement."""
    parser = IncomeStatementParser()
    parser.feed(document)
    parser.close()
    tags = set()
    for heading, rows in parser.tables:
        labels = [
            next((label for parts in cells if (label := normalize_label("".join(parts)))), "")
            for cells, _ in rows
        ]
        if not INCOME_HEADING.search(normalize_label(heading)) and not any(
            INCOME_HEADING.match(label) for label in labels[:3]
        ):
            continue
        anchors = set().union(*(facts & INCOME_ANCHORS for _, facts in rows))
        if len(anchors) < 2:
            continue
        top_lines = []
        for label, (_, facts) in zip(labels, rows):
            if facts & INCOME_ANCHORS:
                break
            if facts and REVENUE_LABEL.fullmatch(label):
                top_lines.append((label, facts))
        totals = [facts for label, facts in top_lines if label.startswith("total ")]
        for facts in totals or [facts for _, facts in top_lines]:
            tags.update(facts)
    return next(iter(tags)) if len(tags) == 1 else None
