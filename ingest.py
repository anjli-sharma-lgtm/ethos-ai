"""Turn the NITI Aayog PDF into page-bound text chunks.

Run:  python ingest.py            build chunks.json and print a page report
      python ingest.py --show 5   also print 5 sample chunks

Steps: read lines with their position and font -> group them into units
(paragraphs or whole table rows) -> pack units into chunks, one page at a time.
"""
import argparse
import json
import re
import sys
import urllib.request

import pymupdf

from config import CHUNKS_PATH, PDF_PATH, PDF_URL

MIN_PAGES = 40        # stop if the PDF is shorter than this
LOW_TEXT_WORDS = 20   # pages under this are dividers or blanks: reported, not chunked
SKIP_SECTIONS = {"Contents"}
TARGET_WORDS = 180    # a new heading starts a new chunk only past TARGET_WORDS / 2
MAX_WORDS = 250
OVERLAP_WORDS = 30

# Layout facts measured from this PDF (points; the page is 595 wide).
PAGE_NUMBER_TOP = 775     # printed page numbers sit below this height
FOOTNOTE_SIZE = 8.5       # footnotes are 8 pt, superscript markers are 7 pt
HEADING_SIZE = 14
CHAPTER_SIZE = 20         # a single letter this big is a decorative first letter
BOX_LEFT = 95             # text in a grey "Box" starts right of this, body text left of it
RIGHT_COLUMN = 285        # "Its Implications" text starts right of this
FULL_WIDTH = 400          # body text reaches past this, "The Issue" text does not
GUIDE_SPLIT = 220         # line between question and strategy in the Appendix 1 tables


def download_pdf():
    """Setup only: fetch the PDF once."""
    if not PDF_PATH.exists():
        PDF_PATH.parent.mkdir(parents=True, exist_ok=True)
        print("Downloading", PDF_URL)
        urllib.request.urlretrieve(PDF_URL, PDF_PATH)


def clean(text):
    return re.sub(r"\s+", " ", text).strip()


def join_lines(lines):
    """Join wrapped lines. 'sub-' + 'population' becomes 'sub-population'."""
    text = ""
    for line in lines:
        glue = "" if re.search(r"\w-$", text) and line[:1].islower() else " "
        text = clean(text + glue + line)
    return text


def read_blocks(page):
    """Return (printed page number or None, text blocks from top to bottom)."""
    printed, blocks = None, []
    for raw in page.get_text("dict")["blocks"]:
        lines = []
        for line in raw.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            size = max((s["size"] for s in spans), default=0)
            if size > FOOTNOTE_SIZE:   # drops footnotes, then superscript markers
                text = clean("".join(s["text"] for s in line["spans"] if s["size"] > FOOTNOTE_SIZE))
                lines.append({"text": text, "size": size, "font": spans[0]["font"]})
        if not lines:
            continue
        text = join_lines([l["text"] for l in lines])
        x0, y0, x1, _ = raw["bbox"]
        if y0 > PAGE_NUMBER_TOP:
            printed = int(text) if text.isdigit() else printed
            continue
        blocks.append({"text": text, "x0": x0, "x1": x1, "y0": y0,
                       "size": lines[0]["size"], "font": lines[0]["font"]})
    return printed, sorted(blocks, key=lambda b: (b["y0"], b["x0"]))


def guide_rows(page, blocks):
    """Appendix 1 tables: one unit per question, with all its strategies.

    A horizontal line across the left column marks where each row starts.
    """
    edges = sorted({round(d["rect"].y0) for d in page.get_drawings()
                    if d["rect"].height < 2 and d["rect"].x0 < 90 and abs(d["rect"].x1 - GUIDE_SPLIT) < 5})
    units, stage = [], None
    first_edge = edges[0] if edges else float("inf")
    outside = [b for b in blocks if b["y0"] < first_edge - 5]
    for top, bottom in zip(edges, edges[1:]):
        row = [b for b in blocks if top - 2 <= b["y0"] < bottom - 2]
        if not row or row[0]["text"].startswith("Consideration"):
            continue
        if len(row) == 1:                      # blue bar such as "Data Collection"
            stage = row[0]["text"]
            continue
        question = " ".join(b["text"] for b in row if b["x0"] < GUIDE_SPLIT)
        strategies = [b["text"] for b in row if b["x0"] >= GUIDE_SPLIT]
        units.append({"stage": stage, "question": question, "strategies": strategies})
    return outside, units


def issue_columns(blocks):
    """'The Issue / Its Implications' tables: read the left column, then the right."""
    out, i = [], 0
    while i < len(blocks):
        out.append(blocks[i])
        i += 1
        if not out[-1]["text"].startswith("The Issue Its Implication"):
            continue
        out[-1]["text"] = "The Issue:"
        left, right = [], []
        # The table ends at a heading or at body text that spans the page width.
        while i < len(blocks) and blocks[i]["size"] < HEADING_SIZE:
            b = blocks[i]
            if b["x0"] < RIGHT_COLUMN and b["x1"] > FULL_WIDTH:
                break
            (right if b["x0"] >= RIGHT_COLUMN else left).append(b)
            i += 1
        out += left + [{**out[-1], "text": "Its Implications:"}] + right
    return out


def page_units(page, blocks, state):
    """Label every paragraph or table row with its section heading.

    `state` carries the current chapter, section and box from page to page.
    """
    def section():
        return " > ".join(p for p in (state["chapter"], state["box"] or state["section"]) if p)

    rows = []
    if state["chapter"].startswith("Appendix 1") or any(b["text"] == "Appendix 1" for b in blocks):
        blocks, rows = guide_rows(page, blocks)

    units, drop_cap, after_box_title = [], "", False
    for b in issue_columns(blocks):
        text = b["text"]
        if b["size"] >= CHAPTER_SIZE and len(text) == 1:
            drop_cap = text
            continue
        if b["size"] >= HEADING_SIZE and "Oblique" in b["font"] and state["chapter"].startswith("Appendix"):
            state["chapter"] += ": " + text     # subtitle under "Appendix 1"
        elif b["size"] >= CHAPTER_SIZE or text == "FOREWORD":
            state.update(chapter=text.capitalize() if text.isupper() else text, section="", box="")
        elif b["size"] >= HEADING_SIZE and "Black" in b["font"]:
            if text.startswith("Box"):
                state["box"] = text
                after_box_title = True
                continue
            if after_box_title:                 # a box title split over two blocks
                state["box"] += " " + text
            else:
                state.update(section=text, box="")
        else:
            if b["x0"] < BOX_LEFT:
                state["box"] = ""
            unit = {"section": section(), "text": drop_cap + text, "table": False}
            if units and units[-1]["section"] == unit["section"] and text[0].islower() \
                    and units[-1]["text"][-1] not in ".:;?":
                units[-1]["text"] = join_lines([units[-1]["text"], text])   # sentence split by the PDF
            else:
                units.append(unit)
            drop_cap = ""
        after_box_title = False
    for row in rows:
        if row["stage"]:
            state.update(section=row["stage"], box="")
        text = "Question: " + row["question"] + " Mitigation strategies: " + " ".join(
            f"({n}) {s}" for n, s in enumerate(row["strategies"], 1))
        units.append({"section": section(), "text": text, "table": True})
    return units


def split_long(unit):
    """Split a paragraph over MAX_WORDS at sentence ends. Table rows stay whole."""
    if unit["table"] or len(unit["text"].split()) <= MAX_WORDS:
        return [unit]
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.;?])\s+", unit["text"]):
        if current and len((current + " " + sentence).split()) > MAX_WORDS:
            parts.append(current)
            current = ""
        current = clean(current + " " + sentence)
    return [{**unit, "text": t} for t in parts + [current]]


def chunk_page(units, pdf_page, printed_page):
    """Pack units into chunks. Called once per page, so a chunk cannot cross pages.

    Each table row is its own chunk: packing several questions together blurred search.
    """
    groups, current, words = [], [], 0
    for unit in (part for u in units for part in split_long(u)):
        n = len(unit["text"].split())
        new_section = current and unit["section"] != current[-1]["section"]
        table_edge = current and (unit["table"] or current[-1]["table"])
        if current and (table_edge or words + n > MAX_WORDS or (new_section and words >= TARGET_WORDS / 2)):
            groups.append(current)
            last = current[-1]
            current, words = [], 0
            if not (new_section or table_edge):
                tail = " ".join(last["text"].split()[-OVERLAP_WORDS:])
                if len(tail.split()) + n <= MAX_WORDS:
                    current, words = [{**last, "text": "... " + tail}], len(tail.split())
        current.append(unit)
        words += n
    if current:
        groups.append(current)

    chunks = []
    for n, group in enumerate(groups, 1):
        lines, heading = [], None
        for unit in group:                      # write a heading whenever it changes
            if unit["section"] != heading:
                heading = unit["section"]
                lines.append(f"[{heading}]")
            lines.append(unit["text"])
        main_unit = max(group, key=lambda u: len(u["text"].split()))
        chunks.append({"id": f"p{pdf_page}-{n}", "pdf_page": pdf_page, "printed_page": printed_page,
                       "section": main_unit["section"], "text": "\n".join(lines)})
    return chunks


def build(path=PDF_PATH):
    """Return (chunks, page report)."""
    doc = pymupdf.open(path)
    if len(doc) < MIN_PAGES:
        sys.exit(f"Stop: the PDF has {len(doc)} pages, expected at least {MIN_PAGES}.")
    chunks, report = [], []
    state = {"chapter": "", "section": "", "box": ""}
    for number, page in enumerate(doc, 1):
        printed, blocks = read_blocks(page)
        words = sum(len(b["text"].split()) for b in blocks)
        made = []
        if words >= LOW_TEXT_WORDS:
            units = page_units(page, blocks, state)
            if state["chapter"] not in SKIP_SECTIONS:
                made = chunk_page(units, number, printed)
        chunks += made
        report.append({"pdf_page": number, "printed_page": printed, "words": words, "chunks": len(made)})
    if sum(r["words"] for r in report) < 5000:
        sys.exit("Stop: almost no selectable text. This PDF may be scanned images.")
    return chunks, report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", type=int, default=0, help="print this many sample chunks")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    download_pdf()
    chunks, report = build()
    CHUNKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CHUNKS_PATH.write_text(json.dumps(chunks, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"PDF pages: {len(report)}   chunks: {len(chunks)}   saved to {CHUNKS_PATH}")
    print(f"Pages with under {LOW_TEXT_WORDS} words (not chunked):")
    for r in report:
        if r["words"] < LOW_TEXT_WORDS:
            print(f"  PDF {r['pdf_page']:>2}  printed {r['printed_page'] or '-':>2}  words {r['words']}")
    step = max(1, len(chunks) // args.show) if args.show else 1
    for c in chunks[step // 2::step][:args.show]:
        print(f"\n--- {c['id']} | PDF page {c['pdf_page']} | printed page {c['printed_page'] or '-'}"
              f" | {len(c['text'].split())} words\n{c['text']}")


if __name__ == "__main__":
    main()
