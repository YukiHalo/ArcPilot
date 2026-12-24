# 阿派 · ArcPilot（AP）

**你的 AI 硬件研发搭子。**

> 阿派，这五条线帮我理顺一下，拐弯也要等距。旁边那颗电容我刚摆好，别动它。

我们想让阿派从定方案、选料、算成本，一路陪你画原理图、改 PCB。你随时可以接手，改完再交给它。

第一块拿来练手的板子是 [PalmDial 无线力反馈手柄](https://github.com/YukiHalo/PalmDial-Hardware)。

## 先让五条线一起拐个弯

<img src="examples/bend.svg" width="360" alt="五条走线沿同心圆弧等距转弯">

在仓库根目录用 Python 3.10+ 运行，无需安装依赖。

```sh
python -m arcpilot bend --svg preview.svg
python -m arcpilot bend --channel 1.2
```

第一条生成预览，不覆盖同名文件。五条线各宽 0.15 mm，间距也是 0.15 mm，共需 1.35 mm。第二条只给 1.2 mm，程序会提示还差 0.15 mm。

目前能离线算圆弧，也能用 `python -m arcpilot doctor` 检查嘉立创 EDA 官方 CLI 连接。还没接入大模型，也不会改动你的板子。

[开发经验参考](https://github.com/YukiHalo/easyeda-ai-workflow) · #嘉立创EDA AI生态热身赛
