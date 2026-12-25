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


CHECKS = BOOK.with_name("cli-validation.md")
STATES = {"已复现", "部分验证", "未复现", "部分复现", "行为变化"}


def observations(text, records):
    """Join observations by historical number, never by translated title."""
    versions = re.findall(r"^版本 `([\w.-]+)`$", text, re.M)
    if len(versions) != 1:
        raise ValueError("expected one CLI trial version")
    seen = {}
    for line in text.splitlines():
        if not line.startswith("|") or line.startswith(("| 编号 ", "|---")):
            continue
        row = [c.strip() for c in line.split("|")]
        if (len(row) != 5 or row[0] or row[4] or not re.fullmatch(r"#\d+", row[1])
                or row[2] not in STATES or not row[3]):
            raise ValueError("invalid CLI trial row")
        n = number(row[1])
        if n not in records or n in seen:
            raise ValueError(f"unknown or duplicate CLI trial #{n}")
        seen[n] = (row[2], row[3])
    if not seen:
        raise ValueError("empty CLI trial")
    for n, item in records.items():
        status, summary = seen.get(n, ("待复测", item["summary"]))
        item["cli_check"] = {"status": status, "version": versions[0] if n in seen else None}
        if n in seen:
            item["cli_check"]["source"] = "references/cli-validation.md"
            item["summary"] = summary
            item["detail"] = (f"CLI {versions[0]} · {status}\n{summary}\n\n"
                              + "历史原文\n" + item["detail"])
    return records


def load():
    records = parse(BOOK.read_text("utf-8"))
    if len(records) < 102:
        raise ValueError("incomplete snapshot: expected at least 102 cases")
    return observations(CHECKS.read_text("utf8"), records)


def pointers(records, ids):
    result = []
    for i in dict.fromkeys(ids):
        if i not in records:
            raise ValueError(f"missing case #{i}")
        result.append({"id": i, "summary": records[i]["summary"],
                       "cli_check": records[i]["cli_check"],
                       "source": f"references/cases.md#pit-{i}"})
    return result


# Symptoms whose field wording differs substantially from the archival title.
# Match both subject and symptom, e.g. via alignment and via rollback differ.
TOPICS = (
    (("超时|逾时|timeout|http ?500|写入中断",), (4,)),
    (("端口|网标|网络标志", "字|名称|端口名|显示", "压|藏|挪|挡|叠|不见|消失|看不|没有"), (98,)),
    (("泪滴|水滴|teardrop",), (99,)),
    (("叠层|层叠", "保存|恢复|回退|重开|变回|没了|丢失"), (100,)),
    (("供应商编号|供应商编码|器件标准化|供应商料号",), (56,)),
    (("过孔|地孔|via", "重开|重启|回退|恢复原|变回|不保存|没保存"), (82,)),
    (("过孔|地孔|挪孔|补孔", "电源|供电", "不通|未连|断|窄|切|对齐|飞线|鼠线|断开"), (102,)),
    (("地网|地孔|接地|地铜|gnd|铺.*铜", "没接|不通|未连|没连|孤岛|断开|断了"), (89,)),
    (("网标|网名|网络标志|端口|导线|网表", "断路|没连|没碰|没接|未连|悬空|假连|不通"), (40, 16)),
    (("手调|手动|用户", "移动|挪|改过|调整|动过"), (27, 80)),
)


def related(text):
    ids = []
    for patterns, numbers in TOPICS:
        if all(re.search(pattern, text, re.I) for pattern in patterns):
            ids.extend(numbers)
    return list(dict.fromkeys(ids))


# Keep common spoken equivalents close without treating weak matches as mandatory.
def normalize(text):
    for pattern, replacement in (
        ("地过孔|接地孔|接地过孔", "地孔"), ("看不到|不见了|消失|丢失", "隐藏"),
        ("断了|割断|断开", "切断"), ("网标|端口文字", "端口名"),
        ("图层堆叠|层叠", "叠层"), ("泪滴没了", "泪滴隐藏"),
    ):
        text = re.sub(pattern, replacement, text)
    return text.casefold()


def search(records, query, limit=5):
    """Deterministic offline search, exact identifiers before prose matches."""
    query = query.strip()
    if not query or len(query) > 1024:
        raise ValueError("expected a search phrase of 1 to 1024 characters")
    if re.fullmatch(r"#[0-9]+|[0-9]+|[①-⑳㉑-㉟㊱-㊿]", query):
        n = number(query)
        return pointers(records, [n]) if n in records else []

    q = normalize(query).removeprefix("eda.")
    api = re.fullmatch(r"[a-z_][a-z_0-9.]+", q)
    terms = set(re.findall(r"[a-z][a-z0-9_]+", q))
    for part in re.findall(r"[\u4e00-\u9fff]+", q):
        terms.update(part[i:i+2] for i in range(len(part)-1))
    scored = []
    for n, item in records.items():
        title = normalize(item["title"])
        summary = normalize(item["summary"])
        body = normalize(item["detail"])
        if api and not re.search(r"(?<![\w])" + re.escape(q) + r"(?![a-z0-9_])",
                                 title + "\n" + body, re.ASCII):
            continue
        matched = [word for word in terms if word in title or word in body]
        if not matched:
            continue
        score = sum(6 if word in title else 3 if word in summary else 1
                    for word in matched)
        score += 25 if q in title else 15 if q in summary else 8 if q in body else 0
        if api or score >= min(6, len(terms) * 2):
            scored.append((-score, n))
    ids = [] if api else related(query)
    ids.extend(n for _, n in sorted(scored))
    return pointers(records, list(dict.fromkeys(ids))[:limit])
