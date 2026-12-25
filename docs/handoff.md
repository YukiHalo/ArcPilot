# 换个会话继续画

在仓库根目录用 Python 3.10+ 运行。只复制了 Skill 时，在它的目录里把 `-m arcpilot` 换成 `handoff.py`。命令只维护本地记录，不连接 EDA。

```sh
python -X utf8 -m arcpilot checkpoint --project demo --board main --rev 0 --stage research --goal "两路采样" --decision "package=0402" --protect "R1=第一路我调好了，别动 R1" --todo "核对成本"
python -X utf8 -m arcpilot next --project demo --board main 画吧
```

看 `missing` 补齐缺项。先用稳定的工程和板标识，接入 EDA 后按实际对象核对。首次保存用 `--rev 0`，之后传上次读到的 revision。版本冲突先重新读取，再合并仍适用的变化。读错项目不会自动开新档。

```sh
python -X utf8 -m arcpilot checkpoint --project demo --board main --rev 1 --stage schematic --page p1 --baseline sample-a --done "核对成本" --todo "画第二路采样" --zone "输入、滤波、输出" --reference "第一路" --alignment "短线等长，端口同列" --evidence "requirements=需求单第1项" --evidence "selection=选型表第2行"
python -X utf8 -m arcpilot next --project demo --board main 继续
```

- 用 `--stage` 指定当前任务阶段。阶段名见 `checkpoint --help`。切阶段只更新记录，不代表前一阶段验收通过。
- `--decision`、`--constraint`、`--protect`、`--evidence` 可重复传入“键=内容”。保护项用单个对象标识和用户原话，逐个登记，确实解除限制后才用 `--unprotect R1`。一般约束保留原意，由 Agent 核对。
- `--page` 是当前页或 PCB 文档，`--baseline` 是当前快照标识。换页或更换基线会清除当前页面方案及页级证据索引。可以在同一次更新中补入新值。
- 工程证据键为 `requirements selection sample`，页级为 `layout pinmap geometry visual drc stackup return bom`。这些引用仅方便找回资料，程序不会执行内容，也不会据此声称已验证。
- `next` 重新加载手册，列出任务、规则、案例和缺项。可用 `--action` 补充动作。只说“继续”时保留当前阶段，取第一条待办。PCB 任务也支持 `--style` 与 `--board-style`。
- 记录逐版保存在本机 `~/.arcpilot/boards.sqlite3`，沿用 `ARCPILOT_HOME`，按工程和板隔离。交接时需能访问同一份记录。不要在记录里写入密钥，不要上传数据库。
