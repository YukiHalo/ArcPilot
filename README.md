# ArcPilot · AP

**PCB 协同设计与智能布线 Agent**　|　v1.0 开发中

工程师划定改动范围，ArcPilot 计算候选方案。设计者可以检查每一步，在确认前保留原工程。

## 第一个实验

五条等宽走线共用一个圆心转弯。输入线宽、铜边净距、内侧中心线半径和可用通道宽度，检查占用并预览圆弧。示例为合成数据，不需要打开 EDA 或提供模型密钥。

![五线同心 90° 转弯](examples/bend.svg)

在仓库根目录用 Python 3.10 或更新版本运行，无第三方依赖。

```sh
python -m arcpilot bend --count 5 --width 0.15 --gap 0.15 --radius 0.6 --channel 1.5 --svg preview.svg
python -m arcpilot bend --count 5 --width 0.15 --gap 0.15 --radius 0.6 --channel 1.2
python -m unittest discover -s tests -v
```

单位为 mm。第一条命令需要 1.35 mm 通道，中心距 0.30 mm，半径从 0.60 到 1.80 mm。第二条命令的通道短缺 0.15 mm，应拒绝并返回退出码 2。预览只允许创建新文件。

这里的通道宽度是沿法线方向测得的净宽，已扣除外围避让。此实验只验证等宽线束在理想 90° 转弯中的径向占用，不检查实际板上的障碍物、可用转弯空间、阻抗或等长。

## 检查 CLI

```sh
python -m arcpilot doctor
```

安装嘉立创 EDA 专业版桌面客户端，启动编辑器并让 `lceda-pro` 或 `easyeda-pro` 位于 PATH 中。也可用环境变量 `EDA_CLI` 指定可执行文件。命令只调用官方 CLI 的 `doctor`。连接、版本匹配、结果通道全部通过才返回 0。未就绪返回 1。不枚举工程、不启动窗口、不写入设计。

## v1.0 计划

1. 用模型将自然语言和选区转成可核对的改动范围与锁定对象。
2. 根据实际铜层和间距规则生成局部走线方案，显示差异和无法满足的约束。
3. 经工程师确认后在工程副本执行，重开复查网表、DRC 与制造文件，失败保留原件。
4. 用相同输入评测不同模型，发布可复现的通过与拒绝案例。

当前仅实现 CLI 健康检查与离线线束几何实验。模型调用、工程读写及实板验收仍在计划中。

## 项目关系

[掌上力反馈手柄 PalmDial](https://github.com/YukiHalo/PalmDial-Hardware) 是独立硬件验证项目。AP 的开发参考了 [easyeda-ai-workflow](https://github.com/YukiHalo/easyeda-ai-workflow) 积累的工程经验，本仓库独立开发并记录每次变更。

#嘉立创EDA AI生态热身赛
