"""Read the historical case book as data. Never execute examples in it."""
import re
from pathlib import Path
from unicodedata import numeric

BOOK = Path(__file__).resolve().parent / "references" / "cases.md"
HEADING = re.compile(r"^### (#[0-9]+|[①-⑳㉑-㉟㊱-㊿]) (.+)$", re.M)
ANCHOR = re.compile(r'^<a name="pit-\d+"></a>\s*$', re.M)


def number(token):
    if re.fullmatch("[①-⑳㉑-㉟㊱-㊿]", token):
        return int(numeric(token))
    if re.fullmatch("#?[0-9]+", token):
        return int(token.lstrip("#"))
    raise ValueError("expected a case number")


def parse(text):
    records = {}
    heads = list(HEADING.finditer(text))
    if not heads or len(re.findall(r"^### ", text, re.M)) != len(heads):
        raise ValueError("missing or invalid case heading")
    for i, match in enumerate(heads):
        key, title = match.groups()
        n = number(key)
        if n in records:
            raise ValueError(f"duplicate case #{n}")
        end = heads[i+1].start() if i+1 < len(heads) else len(text)
        block = ANCHOR.sub("", text[match.end():end]).strip()
        meta, _, body = block.partition("\n\n")
        summary = re.search(r"^> 摘要：(.+)$", meta, re.M)
        tags = re.search(r"^> 标签：([^｜]+)", meta)
        redirect = n == 30 and summary and "已并入 ④" in summary[1]
        if not summary or not tags or (not body.strip() and not redirect):
            raise ValueError(f"incomplete case #{n}")
        records[n] = dict(id=n, original=key, title=title, summary=summary[1].strip(),
                          tags=tags[1].strip().split("、"), silent="静默：是" in meta,
                          detail=block)
    if sorted(records) != list(range(1, len(records)+1)):
        raise ValueError("gap in case numbers")
    return records


def load():
    records = parse(BOOK.read_text("utf-8"))
    if len(records) != 102:
        raise ValueError("incomplete snapshot: expected 102 cases")
    return records


def pointers(records, ids):
    result = []
    for i in sorted(set(ids)):
        if i not in records:
            raise ValueError(f"missing case #{i}")
        result.append({"id": i, "summary": records[i]["summary"],
                       "source": f"references/cases.md#pit-{i}"})
    return result
