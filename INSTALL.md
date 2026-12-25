# 把阿派装到硬件项目

给 Agent 的一句话

> https://github.com/YukiHalo/ArcPilot 请把阿派装到当前项目，跑完自检先听我说需求。不要改已有电路。

## Agent 从这里开始

1. 核对来源和目标。项目已明确时直接用其根目录。只有链接、没有安装意图时先只读检查。目标不清楚时只问装到哪个项目。使用官方仓库的干净副本，已有副本先查本地改动。记录实际提交号。
2. 阅读 `install.py` 和 `arcpilot/SKILL.md`。用 Python 3.10+ 运行下列命令，无需 pip。Windows 也可把 `python` 换成 `py -3`。把占位路径替换成实际绝对路径，源码目录与硬件项目分开。克隆受限可从仓库 Code → Download ZIP 下载，在 GitHub 核对版本。下载 ZIP 时先解压，再从含 install.py 的目录开始。

```sh
git clone --depth 1 https://github.com/YukiHalo/ArcPilot.git "<源码目录>"
git -C "<源码目录>" rev-parse HEAD
python -I -B -X utf8 "<源码目录>/install.py" --check
python -I -B -X utf8 "<源码目录>/install.py" --project "<硬件项目>"
```

3. 切到硬件项目根目录，读 `.agents/skills/arcpilot/SKILL.md`。不依赖宿主自动发现，直接在当前对话使用。只做读手册的任务可以省去 `--eda`。

```sh
python -I -B -X utf8 .agents/skills/arcpilot start --eda
```

顶层 `ready` 表示手册自检，`eda.ready` 只表示官方 CLI 连接。缺少 EDA 时照常整理需求和方案，不写图。若宿主不支持运行命令，按 [清单](arcpilot/references/rules.md) 只读协作，明确未安装。

## 第一次聊什么

新产品先听工程师描述使用场景，复述目标、约束和未知项。一次只问影响下一步的事。下面是示例，别把例子写进用户的真实记录。首次确认后再用稳定的项目名和板名建立记录。

```sh
python -I -B -X utf8 .agents/skills/arcpilot checkpoint --project demo --board main --rev 0 --stage intake --goal "桌面双路采样" --todo "确认输入范围和成本目标"
python -I -B -X utf8 .agents/skills/arcpilot next --brief --project demo --board main 继续
```

老项目先运行第二条，用实际标识替换 demo 和 main。找不到记录先核对本地资料和上次交接，不覆盖原工程。换页、换阶段、接手后重读入口。详见[接力手册](docs/handoff.md)。

## 安装范围

- 只写目标项目的 `.agents/skills/arcpilot/`，在根目录 `AGENTS.md` 末尾补一次指引。重复安装会检查文件。已有指引时保留原文。不注册全局插件，不改系统设置，不启动编辑器。
- 默认记录在用户目录 `.arcpilot`，可用 `ARCPILOT_HOME` 指定独立目录。记录、个人风格、临时工程不随安装上传。还没有 Python 或当前项目只读时，可先直接读仓库内的 Skill。
- 更新时用核对过的新副本重复安装命令并加 `--update`。来源不明或有本地改动时停止，先备份比对。卸载前核对目录归属和本地改动，只移除本次安装的目录及对应指引，保留用户记录。
