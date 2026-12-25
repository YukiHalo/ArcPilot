# 双路采样实测

只在独立的 CLI 离线隐藏会话用。新建空白工程 `ArcPilot-D5-Sampling` 或 `ArcPilot-D5-Sampling-Repeat`，保留默认 Board1 和唯一的横版 A4 页，打开该页。使用独立的 `ARCPILOT_HOME`。不操作已有设计。

在仓库根目录运行 `python -X utf8 -m arcpilot.sampling --session 会话 --project 工程UUID --board Board1 --page 图页UUID`，每步追加下列参数。

1. `--inspect` 核对空页、图框和标题栏。`--begin` 在本机登记双路 RC 目标。
2. `--group A` 查看器件、注释和坐标。确认后用 `--group A --apply 预演摘要` 写入并保存。现场、手册或计划变化时重新预演。
3. 核对回读和编辑器导出图。确认后用 `--accept-a 回读baseline` 保护第一路。照第 2 步改用 B。
4. 保存每页的回读 JSON、图面和审核结果。关掉测试会话，重新打开同一工程同一页，更新会话参数，重新 `--inspect`。按位号、脚号、端点比对，忽略列表顺序和线段首尾方向。

写前记录 pending。结果不明，先独立回读。确认整批已落盘后用 `--reconcile 回读baseline` 登记观察结果，仍须验收。部分写入或现场不符时停下核对，禁止直接重跑。工具只支持这个测试样例。
