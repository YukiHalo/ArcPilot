"""Project-local installation. Source checkout or extracted release, Python 3.10+."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

SOURCE = Path(__file__).resolve().parent / "arcpilot"
TARGET = Path(".agents/skills/arcpilot")
INDEX = ".ap-files.json"
HOOK = ".agents/skills/arcpilot/SKILL.md"
NOTE = ("## ArcPilot\n\n硬件任务、交接或恢复会话时先读 [" + HOOK + "](" + HOOK +
        ")。仅在本项目使用。缺少文件时先查 https://github.com/YukiHalo/ArcPilot/blob/main/INSTALL.md 。\n")
FILES = """SKILL.md __init__.py __main__.py agents/openai.yaml arc_check.py arc_lab.py
batches.py bend.py bridge.py bundle.py cases.py coupon.py crosscheck.py guide.py
handoff.py manual.py operations.py pcb_diff.py planning.py references/cases.md
references/cli-validation.md references/operations.md references/rules.md references/simulation.md simulation.py
sample_check.py sampling.js sampling.py style_card.py styles.py""".split()


def check(path):
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(path), "start"]
    p = subprocess.run(cmd, capture_output=True, encoding="utf8", timeout=30)
    if p.returncode:
        raise ValueError("AP 自检未通过 " + p.stderr[-350:])
    result = json.loads(p.stdout)
    if not result["ready"]:
        raise ValueError("手册需核对")
    return result


def plain(path):
    if path.is_symlink() or (path.exists() and
            getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("请使用普通文件或目录 " + str(path))
    return path


def manifest(path):
    result = {}
    for item in path.rglob("*"):
        plain(item)
        key = item.relative_to(path).as_posix()
        if item.is_file() and key != INDEX and "__pycache__" not in item.parts:
            result[key] = hashlib.sha256(item.read_bytes()).hexdigest()
    return result


def install(project, update):
    project = plain(project).resolve(strict=True)
    if not project.is_dir():
        raise ValueError("请指定已有项目目录")
    dest = project
    for part in TARGET.parts:
        dest = plain(dest / part)
    note = plain(project / "AGENTS.md")
    original = note.read_bytes() if note.exists() else b""
    append = HOOK not in original.decode("utf-8-sig")
    existing = dest.exists()
    if existing:
        index = plain(dest / INDEX)
        if not index.is_file() or manifest(dest) != json.loads(index.read_text("utf8")):
            raise ValueError("已有目录来源不明或含本地改动，保留原样。请先比对和备份。")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        candidate, old = Path(tmp) / "arcpilot", Path(tmp) / "original"
        for name in FILES:
            out = candidate / name
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(plain(SOURCE / name), out)
        (candidate / ".gitignore").write_text("*\n", encoding="utf8")
        hashes = manifest(candidate)
        (candidate / INDEX).write_text(json.dumps(hashes, sort_keys=True), encoding="utf8")
        result = check(candidate)
        changed = not existing or hashes != manifest(dest)
        if existing and changed and not update:
            raise ValueError("版本不同，核对后用 --update 更新")
        if note.exists() and note.read_bytes() != original:
            raise ValueError("项目说明已更改，请重试")
        if changed:
            if existing:
                dest.rename(old)
            try:
                candidate.rename(dest)
            except OSError:
                if existing:
                    old.rename(dest)
                raise
        if append:
            with note.open("ab" if note.exists() else "xb") as f:
                f.write((b"\n\n" if original else b"") + NOTE.encode("utf8"))
        result.update(status=("updated" if existing else "installed") if changed else "unchanged",
                      skill=TARGET.as_posix(), entry_added=append)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--check", action="store_true", help="只读自检，不安装")
    target.add_argument("--project", type=Path, help="已有硬件项目目录")
    parser.add_argument("--update", action="store_true", help="仅更新未被本地修改的安装")
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("需要 Python 3.10+")
    if args.check and args.update:
        parser.error("--update 需要 --project")
    try:
        result = check(SOURCE) if args.check else install(args.project, args.update)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
