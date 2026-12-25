# 分享你的画板风格

喜欢别人画的弯，又想保留自己的丝印？可以只拿转弯这一项。

![同心圆弧、成排过孔、圆润电源铜皮和均匀的板边地孔](../examples/silk.svg)

[下载示例 silk.json](../examples/silk.json) · [查看预览图](../examples/silk.svg)

## 先试用

在 ArcPilot 目录运行，也可以让能执行命令的 Agent 代劳。

```sh
python -m arcpilot style preview examples/silk.json --svg preview.svg
```

`changes` 列出差异，`guidance` 是本次合并后的偏好。试用不写入个人配置。把结果交给 Agent，就可以只在当前任务里用。图中仅演示文件选中的转弯、过孔、电源和板边风格，未指定部分沿用示意画法。图下方列出实际展示的选项。

## 选喜欢的留下

```sh
python -m arcpilot style apply examples/silk.json --only turns vias
python -m arcpilot style show
```

去掉 `--only turns vias` 会合并文件里的所有选项。原来的其他偏好不变。个人配置保存在用户目录的 `.arcpilot/style.json`，也可用 `ARCPILOT_HOME` 指定目录。首次使用时没有预设风格。

想做自己的版本，可以复制示例，用 `python -m arcpilot style options` 查看可选值，改好后再试用。用 `python -m arcpilot style reset --only turns` 清除转弯偏好，省略 `--only` 会清空全部个人偏好。

## 分享给别人

```sh
python -m arcpilot style export my-curves.json --only turns vias
python -m arcpilot style preview my-curves.json --svg my-curves.svg
```

把这两个文件发给对方即可。导出只写固定选项和格式版本，省略 `--only` 会导出全部已设置的偏好。命令不会上传文件或覆盖已有导出。预览图也只取分享文件里的选项。

## 只对这次布线生效

```sh
python -X utf8 -m arcpilot guide "整理 PCB 上的过孔" --style examples/silk.json
```

已有板级风格时可以另传 `--board-style 文件名`。两份文件都使用同一格式。逐项从本次、板级、个人设置中选第一个明确的值，结果里的 `sources` 会注明来源。未指定的保持空白。仅读显式指定的文件和个人配置，不自动扫描当前工程。风格只为操作清单提供参考。

## 给 Agent 的约定

- 开始任务时用 `style show` 读取本机偏好。用户指定临时风格时，用 `style preview 文件名` 的结果替代本轮偏好。没有偏好就按任务要求做。
- 电气、制造、结构约束和用户锁定范围优先。可行范围内，当前明确要求优先于个人习惯。遇到冲突，说明取舍。
- 用户说“这次这样画”只对当前任务生效。明确要求记住时才用 `style apply`。社区分享需本人选择。
- 风格命令只提供建议和示意图，不操作 EDA，不更改工程规则。电气检查和 DRC 仍需单独执行。
