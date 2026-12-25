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

- 用 `--stage` 指定当前任务阶段。阶段名见 `checkpoint --help`。切阶段只更新记录，不代表前一阶段验收通过。只说“跑 DRC”时，`next` 会带上当前原理图或 PCB 的检查项。PCB 验收还会提示缺失的回流证据。
- `--decision`、`--constraint`、`--protect`、`--evidence` 可重复传入“键=内容”。保护项用单个对象标识和用户原话，逐个登记，确实解除限制后才用 `--unprotect R1`。一般约束保留原意，由 Agent 核对。
- `--page` 是当前页或 PCB 文档，`--baseline` 是当前快照标识。换页或更换基线会清除当前页面方案及页级证据索引。可以在同一次更新中补入新值。
- 实画时，`checkpoint` 和 `plan` 都用 `--snapshot 文件` 代替示例的 `--baseline sample-a`，按文件内容算 SHA-256。每批核对工程、板和文档，分别回读当前页源文件，保持相同序列化方式。不要复用上次文件。若基线变化，核实差异、保护手调、补齐本页记录后再预演。程序无法判断文件是否刚从编辑器取回。
- 工程证据键为 `requirements selection sample`，页级为 `layout pinmap geometry visual drc stackup return bom`。这些引用仅方便找回资料，程序不会执行内容，也不会据此声称已验证。
- `next` 重新加载手册，列出任务、规则、案例和缺项。可用 `--action` 补充动作。只说“继续”时保留当前阶段，取第一条待办。PCB 任务也支持 `--style` 与 `--board-style`。
- 记录逐版保存在本机 `~/.arcpilot/boards.sqlite3`，沿用 `ARCPILOT_HOME`，按工程和板隔离。交接时需能访问同一份记录。不要在记录里写入密钥，不要上传数据库。

## 可编辑板框

常规外形用板框层的单个原生图形，保留尺寸和半径参数。矩形在结构允许时加 R 角，圆形保留圆心和半径。只有异形及特殊要求才逐段画线或圆弧。换板框前先核对授权、现有开槽、安装孔和板边器件。

本机 CLI 4.1.140 的 `pcb_MathPolygon.createPolygon` 支持下列输入，长度为 mil。

- 矩形用 `['R', 左, 上, 宽, 高, 旋转角, 圆角半径]`。未旋转时下边为上边减高度。最后两项不能省。
- 圆形用 `['CIRCLE', 圆心X, 圆心Y, 半径]`。

比对板框层图元的 `path` 或 `getState_Polygon().getSource()`。直线拼出的矩形即使外观相同，也不能按原生矩形验收。保存重开后核尺寸、锁状态、孔边距与 DRC。不要为试改半径临时改动用户工程。

## PCB 手调后核对

每次确认同一工程、板和当前页后，保存 `eda.sys_FileManager.getDocumentSource()` 的原始单页文本。分别留好交接前、人工改完、完工重开三份。先用前两份找出改动，再按实测位置登记保护，第三份只在验收时加入。

```sh
python -X utf8 -m arcpilot.pcb_diff before.txt manual.txt
python -X utf8 -m arcpilot.pcb_diff before.txt manual.txt finish.txt
```

只复制 Skill 时直接运行 `python -X utf8 pcb_diff.py` 加同样的文件名。验收时看 `review`，逐项解释现有对象变化、删除对象重现和新增锁。只查相同 ID 或端点、角度、层和网络相同的整段旧线，拆段或近似重画另验。只读对比单页 PCB 图元，不能判定改动者、快照时效或电气正确性。只传两份时返回 0 表示完成比对。三份时有待复核项返回 1。格式错误、页号不同等返回 2。

## 先预演一次

接上面的例子，计划只改第二路的 R2。

```sh
python -X utf8 -m arcpilot plan --project demo --board main --rev 2 --page p1 --baseline sample-a --op draw --target R2 --intent "补第二路采样，保留第一路"
```

电路验证用 [simulate 阶段和仿真报告](../arcpilot/references/simulation.md)。出板前用 `next --action release` 核对缺项。下面的 simulation 只表示改图预演。

把目标改成 `--target R1` 再试，`blocked.protected` 会带回用户原话，`simulation` 为空。可重复传 `--target` 列出所有会改动的对象。只要有一个受保护，本次整组停下。只读参考对象不列入改动目标。固定接口放好后，单独记 `--protect J1=左侧固定`。它只限制 Agent 的计划。除非用户明确要求，不给器件、板框或走线加编辑器锁，也不解除已有锁。换阶段时用 `--todo` 留下一项明确任务。“继续吧”“那就接着做”会取回第一项待办。有新限制时按原话重新取清单。只说“继续”却没有待办时，`missing` 会列出 `todo`。

| 动作 | 当前阶段 | 重点 |
|---|---|---|
| `draw`、`annotate` | schematic | 分区、参考通道、对齐、器件用途与网表 |
| `add-chip` | schematic | 加查选型、成本、引脚和外围 |
| `replace-part` | schematic 或 pcb | PCB 阶段也回查原理图，同时列出回流和装配复查项 |
| `route` | pcb | 板级约定、叠层、网络和手调保护 |

- `next` 负责提醒，`plan` 用明确动作核对记录。未支持的动作直接报错。预演会返回目标、规则版本、预期改动和需要重查的项目 `recheck`，不会修改进度或验收记录。
- 退出码 0 表示已生成一项离线预演，1 表示已拦截并给出原因，2 表示参数或读取出错。三种情况都没有 EDA 写权限。
- 重查时传入 `--expect 上次的plan_id`。记录版本、动作、目标、规则或适用风格变化会让旧计划失效。手调后先读当前编辑器。磁盘可能还是旧版，先留两份快照，核对后再保存，切忌先重开。按新坐标更新保护记录和 `--snapshot`，删除的线重新按现有焊盘规划，保留未删线段和人工丝印。
- 当前只核对**申报的范围和依赖**。保护对象按标识匹配，大小写不敏感，`R1` 包含 `R1.1`，不包含 `R10`。区域保护、自然语言约束和目标遗漏需对照工程另查。程序不会自动探测编辑器手调，也不会拦截绕开 AP 的操作。

## 有限修正与对账

用 `python -B -X utf8 -m unittest discover -s tests -p test_batches.py -v` 复现。D4 的 `arcpilot.batches.run` 只供离线适配器调用。传入工程、板、计划编号、逐对象目标值、适配器以及原预演参数。基线取自 `batches.digest(完整对象表)`，操作前复核计划和快照。适配器按工程、板、页隔离，`apply` 须在写入时比对传入的快照摘要，`read` 须独立取稳定全量值。操作仍可能落地时必须返回 None。

每轮先记改动范围和预期值，写完独立回读。只在已完成项不回退、范围外没变化、剩余项减少时补缺，包含首次在内最多三轮。模拟通过也不会自动勾掉待办。

- `next` 发现 inflight、correcting 或 unknown 会加载恢复清单并拦住新计划。确认旧操作已经停止后，用 `batches.reconcile(工程, 板, 批次编号, 适配器)` 只读对账。
- 超时即停止。未写入、部分写入、全部符合但待验、现场漂移分别记作 not_written、partial、applied_pending、drift。结果未知继续锁定。发生改动后用新基线再规划，保留手调。
- 这里核对的是申报的模拟对象值。几何、电气、保存重开和编辑器并发写入要在实机另验。

## 项目记录与续作

每次确认新要求就用 `checkpoint` 记录。AP 无法读取宿主未交给它的聊天。换会话后用同一工程和板运行 `next`，先看保护原话、未决问题、证据和上一批结果，再核对任务清单。切换阶段会立即返回清单，避免从比价切到画图时漏掉排版要求。

接上文第 2 版记录试一下。

```sh
python -X utf8 -m arcpilot checkpoint --project demo --board main --rev 2 --issue "label=端口字是否压线" --pin-action parts
python -X utf8 -m arcpilot next --project demo --board main 继续
python -X utf8 -m arcpilot history --project demo --board main --rev 1
python -X utf8 -m arcpilot manual --project demo --board main --action schematic
```

- `--issue` 记录待确认的问题，确认后用 `--resolve label`。如需额外保留选料清单，用 `--pin-action parts`。它在恢复任务和预演时生效，用 `--unpin-action parts` 解除。
- 需要更新已有决定时，明确写出 `--revise decision.package --decision "package=0603"`。限制、问题和总目标分别用 `constraint.键`、`issue.键`、`goal`。只有用户确认变更时才用。超长要求请逐项登记，单条最多 2048 字符，超长会拒收。
- 每次从完整记录生成交接摘要。已完成超过三项时保留最近三项及总数，批次保留意图、差异目标、状态和余项。按 `history_revision` 读取原版可查完整过程。历史只能查阅，不能用来回滚当前进度。出现异常时 `batch.local_case` 索引本地复现资料，不会自动公开。
- 交接摘要只缩短项目记录的显示。完整记录仍保存在本地。换页或换基线时，旧的页级证据仅能从历史查阅。换电脑需要迁移记录，不能靠旧聊天摘要接管。

### 手册短版

保存检查点时按内容归档手册，首次、内容更新、换阶段或距上次生成超过 30 天时重建索引。[手册正文](手册维护.md)合计超过 1500 行或 160 KB 时，`manual.review` 会提示。相同版本复用已有候选。用 `manual --action schematic` 查看短版，附加 `--rev 版本 --source cases.md` 查当时的原文和例外。

生成时核对编号、触发条件、必读项和证据。索引失败会保留用户的更新，修好后再次登记才能预演。用 `next --brief` 和 `plan --brief` 按操作合并案例，保留当前规则和拦截结果。用 `python -B -X utf8 -m unittest discover -s tests -p test_compression.py -v` 复测。
