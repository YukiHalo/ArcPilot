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

## 先预演一次

接上面的例子，计划只改第二路的 R2。

```sh
python -X utf8 -m arcpilot plan --project demo --board main --rev 2 --page p1 --baseline sample-a --op draw --target R2 --intent "补第二路采样，保留第一路"
```

把目标改成 `--target R1` 再试，`blocked.protected` 会带回用户原话，`simulation` 为空。可重复传 `--target` 列出所有会改动的对象。只要有一个受保护，本次整组停下。只读参考对象不列入改动目标。

| 动作 | 当前阶段 | 重点 |
|---|---|---|
| `draw`、`annotate` | schematic | 分区、参考通道、对齐、器件用途与网表 |
| `add-chip` | schematic | 加查选型、成本、引脚和外围 |
| `replace-part` | schematic 或 pcb | PCB 阶段也回查原理图，同时列出回流和装配复查项 |
| `route` | pcb | 板级约定、叠层、网络和手调保护 |

- `next` 负责提醒，`plan` 用明确动作核对记录。未支持的动作直接报错。预演会返回目标、规则版本、预期改动和需要重查的项目 `recheck`，不会修改进度或验收记录。
- 退出码 0 表示已生成一项离线预演，1 表示已拦截并给出原因，2 表示参数或读取出错。三种情况都没有 EDA 写权限。
- 重查时传入 `--expect 上次的plan_id`。记录版本、动作、目标、规则或适用风格变化会让旧计划失效。手调后先独立读取最新快照，更新 `--baseline` 和需要锁定的对象，再重新规划。
- 当前只核对**申报的范围和依赖**。保护对象按标识匹配，大小写不敏感，`R1` 包含 `R1.1`，不包含 `R10`。区域保护、自然语言约束和目标遗漏需对照工程另查。程序不会自动探测编辑器手调，也不会拦截绕开 AP 的操作。

## 有限修正与对账

用 `python -B -X utf8 -m unittest discover -s tests -p test_batches.py -v` 复现。D4 的 `arcpilot.batches.run` 只供离线适配器调用。传入工程、板、计划编号、逐对象目标值、适配器以及原预演参数。基线取自 `batches.digest(完整对象表)`，操作前复核计划和快照。适配器按工程、板、页隔离，`apply` 须在写入时比对传入的快照摘要，`read` 须独立取稳定全量值。操作仍可能落地时必须返回 None。

每轮先记改动范围和预期值，写完独立回读。只在已完成项不回退、范围外没变化、剩余项减少时补缺，包含首次在内最多三轮。模拟通过也不会自动勾掉待办。

- `next` 发现 inflight、correcting 或 unknown 会加载恢复清单并拦住新计划。确认旧操作已经停止后，用 `batches.reconcile(工程, 板, 批次编号, 适配器)` 只读对账。
- 超时即停止。未写入、部分写入、全部符合但待验、现场漂移分别记作 not_written、partial、applied_pending、drift。结果未知继续锁定。发生改动后用新基线再规划，保留手调。
- 这里核对的是申报的模拟对象值。几何、电气、保存重开和编辑器并发写入要在实机另验。
