"""Read-only task guide. Callable directly from a standalone skill directory."""
import argparse
import json
import re
import sys
from pathlib import Path

if __package__:
    from . import cases, operations, styles
else:
    # Isolated Python omits the script directory. Load only our adjacent modules.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cases
    import operations
    import styles

# Fixed action triggers are independent of keyword search and ranking.
REQUIRED = {
    "recover": (4, 9, 30), "intake": (), "create": (73,), "research": (58,), "parts": (19, 54, 56, 81),
    "schematic": (4, 14, 16, 17, 35, 40, 51, 79, 98),
    "pcb": (4, 21, 57, 68, 83, 99, 100, 101, 102),
    "review": (35, 40, 49, 79, 98), "simulate": (), "release": (94, 95), "bench": (),
}

REFS = Path(__file__).resolve().parent / "references"
PATTERNS = {
    "recover": r"超时|逾时|timeout|http ?500|写入中断",
    "intake": r"需求|新板|新项目|新建.{0,10}工程|想做|做个|做一[个块]|设计一块|开发一款",
    "create": r"(?:新建|创建|改名|重命名).{0,10}(?:工程|项目|板子|板卡)|(?:工程|项目|板子|板卡).{0,6}(?:改名|重命名)|新建板|批量放件",
    "research": r"调研|对比|比较|比价|成本|预算|估价|价格|竞品|选型|查库存|便宜|比一下|多少钱|性价比|(?:每[片块套]|单板|物料).{0,10}\d+(?:\.\d+)?\s*元",
    "parts": r"供应商编号|供应商料号|器件标准化|选料|换料|替代|换.{0,6}(?:芯片|封装|器件|电阻|电容)|料号",
    "schematic": r"原理图|(?:器件|元件|零件|电阻|电容|芯片|位号).{0,10}(?:用途注释|功能注释|加注释|单独加网络)|独立网标|画.{0,10}(?:路|采样|电路|主控|模块|电源|接口)|接线|网标|端口文字|网名|图框|图面|排版|路.{0,8}(?:排齐|排整齐|排成一排)",
    "pcb": r"pcb|地孔|布线|走线|过孔|铺铜|泪滴|板框|圆弧|丝印|回流|根线|条线|摆一下元器件|摆件|叠层"
           r"|圆板|(?:圆形|矩形|异形|方形|圆角)板|(?:板子|电路板).{0,5}(?:圆角|圆形|矩形)|加.{0,2}r角"
           r"|(?:固定|锁定|解锁).{0,4}(?:排针|接口|插座|器件|元件|焊盘|图元)"
           r"|(?:排针|接口|插座|器件|元件|焊盘|图元).{0,6}(?:锁定|解锁|手动调|手调|固定)"
           r"|这种锁定|被锁定的对象",
    "review": r"审查|复核|验收|(?:板子|pcb|原理图)做完|drc|检查原理图|网表|查图|电气检查",
    "simulate": r"仿真|spice|瞬态分析|频率响应|容差扫描",
    "release": r"发板|出板|生产文件|(?:提交|发|送|准备|正式)加工|gerber|smt|送厂|打样|下单|贴装|贴片|加工文件|投产|bom",
    "bench": r"实测|样机|联调|上板|烧录|调试",
}
STOP = re.compile(r"先别|暂不|不要|不用|不能|别再|别动|禁止|不改|不画|别画|先不|无需|别布")


def infer(task):
    # Hints only. An omitted or misunderstood action can never authorise a write.
    actions = set()
    for clause in re.split(r"[，。；！？,;!?\n]|(?=只(?:做|看|查|算|比较|对比|调研))", task.lower()):
        # “PCB 先不动” and “先不动 PCB” both exclude a separate PCB task.
        clause = re.sub(r"(?:pcb|原理图|板子|布局|布线)\s*(?:先|暂时|暂|都)?"
                        r"(?:不要|不必|不|别|无需)(?:修改|改|画|动|做|调整)", "", clause)
        clause = STOP.split(clause, 1)[0]
        if re.search(r"只(?:做|看)?(?:调研|比较|对比|查价|查价格|估价|算成本)|只看.{0,8}(?:成本|预算|价格)", clause):
            actions.add("research")
            continue
        if re.search(r"(?:新增|加|添加|换|替换).{0,9}(?:芯片|封装)|换料", clause):
            actions.update(("parts", "schematic"))
        actions.update(k for k, rx in PATTERNS.items() if re.search(rx, clause))
    return actions


def rules_for(actions):
    rules = {}
    seen = set()
    for line in (REFS / "rules.md").read_text("utf-8").splitlines():
        if not line.startswith("| "):
            continue
        groups, key, text = (cell.strip() for cell in line.strip("|").split("|"))
        if groups == "动作":
            continue
        if not set(groups.split()) <= PATTERNS.keys() or key in seen or not text:
            raise ValueError("invalid rule table")
        seen.add(key)
        if actions.intersection(groups.split()):
            rules[key] = text
    if actions and not rules:
        raise ValueError("missing required rules")
    return rules


def guide(task, explicit=(), *, board_style=None, style=None):
    actions = infer(task) | set(explicit)
    if not actions <= PATTERNS.keys():
        raise ValueError("unknown action")
    required = {n for a in actions for n in REQUIRED[a]}
    if actions - {"research", "intake"}:
        required.update(cases.related(task))
    result = {
        "actions": [k for k in PATTERNS if k in actions],
        "can_write": False,
        "rules": rules_for(actions),
        "required_cases": cases.pointers(cases.load(), sorted(required)),
        "next": ("核对动作和缺项。仅返回清单，未操作工程。" if actions else
                 "先读本板进度与禁改项，明确当前动作后重查。不要猜测下一步。"),
    }
    if "pcb" in actions:
        result["style"] = styles.resolve(board_style, style)
    elif board_style or style:
        raise ValueError("styles require a PCB task")
    return result


def register(parser):
    choice = parser.add_mutually_exclusive_group()
    parser.add_argument("--brief", action="store_true", help="merge reviewed cases by operation")
    choice.add_argument("--review", action="store_true", help="find new or stale manual entries")
    choice.add_argument("--search", help="search cases by phrase, API or number")
    choice.add_argument("--case", help="read a case by its original number")
    parser.add_argument("--board-style", type=Path, help="explicit board preferences")
    parser.add_argument("--style", type=Path, help="override preferences for this task only")
    parser.add_argument("task", nargs="?", default="")
    parser.add_argument("--action", choices=tuple(PATTERNS), action="append", default=[])


def show(args):
    if args.review:
        if args.task or args.action or args.board_style or args.style or args.brief:
            raise ValueError("use --review on its own")
        result = operations.audit(cases.load())
    elif args.search is not None:
        if args.task or args.action or args.board_style or args.style:
            raise ValueError("choose search or an action")
        matches = cases.search(cases.load(), args.search)
        result = {"matches": matches, "can_write": False}
        if args.brief:
            result = operations.shorten(dict(required_cases=matches, can_write=False))
    elif args.case is not None:
        if args.brief:
            raise ValueError("use --case on its own for the original evidence")
        if args.task or args.action or args.board_style or args.style:
            raise ValueError("choose a case or an action")
        n = cases.number(args.case)
        records = cases.load()
        if n not in records:
            raise ValueError("unknown case")
        item = records[n]
        result = {"cli_check": item["cli_check"], "summary": item["summary"], **item}
        result["title"] = "历史标题 · " + item["title"]
        if n == 30:
            result["redirect"] = records[4]
    else:
        result = guide(args.task, args.action, board_style=args.board_style, style=args.style)
        if args.brief:
            result = operations.shorten(result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    register(parser)
    try:
        show(parser.parse_args())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
