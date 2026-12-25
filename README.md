# 阿派 · ArcPilot（AP）

**你的 AI 硬件研发搭子。**

> 阿派，这 5 条线帮我理顺一下。

![五条 PCB 走线化作弯道，车沿着中间的引导线行驶](assets/track-flow-2a376f4d.svg)

想做什么，给谁用，预算多少？咱们先把需求聊清楚，再一起做市场调研、比方案、选器件、算成本。

方案定了，就用嘉立创 EDA 画原理图、摆器件、布线。关键电路先跑[仿真](arcpilot/references/simulation.md)，出板前再复核。板子打回来，再一起调试、找问题、改下一版。你随时可以接手，改完再交给阿派。

第一块拿来练手的板子是 [PalmDial 无线力反馈手柄](https://github.com/YukiHalo/PalmDial-Hardware)。

## 怎么用

把这个仓库的链接发给你的 Agent，告诉它“在当前项目装好阿派，先听我讲需求”。

[安装与首次使用](INSTALL.md) · [给 Agent 的入口](arcpilot/SKILL.md)

## 为什么每颗器件都单独画？

[![双路 RC 低通滤波器的 A 通道示意图，三处 OUT_A 连在一起](assets/rc-labels-87c37717.svg)](assets/rc-labels-87c37717.svg)

三处 `OUT_A` 是同一个网络，连着 R1、C1 和 J2。挪动 C1 时，带上两端的网标就行，旁边的线不用重画。

Agent 按网表逐脚核对连接。想知道 C1 有什么用？看它旁边的注释就行。

[查看嘉立创 EDA 双路原图](assets/rc-eda-b9af2c26.png)

[试画一块板](docs/首次试画.md) · [开发记录](docs/开发顺序.md#开发接力) · [查画板手册](arcpilot/SKILL.md) · [换个会话继续画](docs/handoff.md) · [分享画板风格](docs/styles.md) · [开发经验参考](https://github.com/YukiHalo/easyeda-ai-workflow) · #嘉立创EDA AI生态热身赛
