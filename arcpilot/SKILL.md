---
name: arcpilot
description: 处理硬件需求、调研选料、嘉立创 EDA 原理图与 PCB、打样验收。接手已有硬件工程、恢复会话或换阶段时重读此入口。
---

# 阿派

接手或上下文压缩后，先重读本页，再按当前动作取清单。只说“继续”时核对当前板、手调禁区和下一项，任务不明别猜。

首次使用先听需求。用 Python 3.10+ 在此目录运行 `python -I -B -X utf8 . start`。需要连接编辑器时加 `--eda`，分别看手册和 EDA 状态。接手时优先查本板记录，找不到时先核标识和已存的设计记录。

- 已有记录用 `python -X utf8 handoff.py next --brief --project 工程 --board 板 继续`。有新要求时把“继续”换成原话。
- 没有记录用 `python -X utf8 guide.py --brief "本次任务"`。漏掉动作就补 `--action schematic` 等。无 Python 时查[阶段清单](references/rules.md)。
- 遇到问题查[操作速查](references/operations.md)或 `guide.py --brief --search "现象"`。有版本差异再用 `guide.py --case 编号` 查证据，待复测项先在副本验证。

选型时列风险，原理图后做[电路仿真](references/simulation.md)，出板前用当前版本复核。改图预演、DRC 和样机实测各自留证。

确认决定或手调后用 `handoff.py checkpoint --help` 登记。换阶段重新取清单，每批改图前重新读源，用 `handoff.py plan --brief --snapshot 文件` 预演。固定和手调用 `--protect` 约束 Agent，默认不改编辑器锁。交接留 `--todo`。有拦截就停，超时先独立对账。清单不授予写权限。
