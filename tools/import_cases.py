"""Generate a review copy of the handbook snapshot without touching the source."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arcpilot.cases import parse

HEADER = """# 历史案例库

来源为 YukiHalo 的 [easyeda-ai-workflow](https://github.com/YukiHalo/easyeda-ai-workflow)《EDA 工具手册·坑档案》。按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 转载并整理。保留原编号、摘要和证据，重建锚点，调整相对链接，去掉旧索引。

案例记录当时的行为，含已退役的工具与接口。仅作历史资料。执行前按当前版本核对能力，不直接运行案例中的脚本。文中的手册章节和工具路径指来源仓库。
"""


def snapshot(source):
    records = parse(source)
    chunks = [HEADER]
    for i, record in sorted(records.items()):
        detail = record["detail"].replace(
            "](../examples/live_fixture.py)",
            "](https://github.com/YukiHalo/easyeda-ai-workflow/blob/main/examples/live_fixture.py)")
        heading = f'### {record["original"]} {record["title"]}'
        chunks.append(f'<a name="pit-{i}"></a>\n{heading}\n\n{detail}\n')
    return "\n".join(line.rstrip() for line in "\n".join(chunks).splitlines()) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = snapshot(args.source.read_text("utf-8-sig"))
    current = parse(result)
    print(f"{len(current)} cases, {sum(x['silent'] for x in current.values())} silent")
    if args.base:
        base = parse(snapshot(args.base.read_text("utf-8-sig")))
        print("new", sorted(current.keys() - base.keys()))
        print("changed", sorted(k for k in current.keys() & base.keys() if current[k] != base[k]))
        if base.keys() - current.keys():
            parser.error("old cases removed")
    if args.check:
        if args.output.read_text("utf-8") != result:
            parser.error("snapshot does not match source")
    else:
        with args.output.open("x", encoding="utf-8", newline="\n") as out:
            out.write(result)


if __name__ == "__main__":
    main()
