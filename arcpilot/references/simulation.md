# 出板前把仿真跑一遍

1. 选方案时把风险写成可验证的问题。按需求编号列输入范围、负载、温度、器差、通过条件和模型来源。条件未定就标待确认。
2. 原理图完成后，对照网表和 BOM 核参数，用适用的解析模型或仿真器跑标称、边界与故障工况。留输入、工具版本、原始输出和判据。收敛失败、模型缺失或超出适用范围都记 pending。失败保留原数据，改后再跑。
3. PCB 完成后带入实际叠层、寄生和负载，逐项复核受影响的电源、信号和回流。核对当前需求与所有案例，不能只选通过的项。新基线重新登记，复用时写明依据。上板后用同工况的波形对照。

## 跑一个可复算的例子

从 Skill 目录运行。串联 R、对地 C，初始未充电，理想阶跃、输出空载。相对残差为 exp(−t/RC)。扫标称及四组容差角点。

```sh
python -I -B -X utf8 simulation.py --r-ohm 1000 --c-nf 100 --r-pct 1 --c-pct 10 --sample-us 500 --max-error-pct 1
```

500 µs 最差残差约 1.11%，超过 1%，退出码 1。只改成 550 µs 后约 0.71%，退出码 0。这个算例不含源阻抗、ADC 采样电容或版图寄生，不能代替实际产品仿真。

## 登记报告

取当前板记录中的 project、board、page、baseline 原值。下例只示意格式，实际报告要与原始数据一起保存。同一基线重新登记时保留原有案例编号，不能删掉失败项。

```json
{
  "project":"demo", "board":"main", "page":"pcb", "baseline":"rev1",
  "cases":[
    {"id":"S1", "status":"fail", "model":"ideal RC", "conditions":"1k ±1%, 100nF ±10%, 500us", "criterion":"残差 ≤1%", "result":"1.11%", "artifact":"rc-500.json"},
    {"id":"S2", "status":"pending", "reason":"待取得采样输入模型"}
  ]
}
```

- pass 和 fail 均需模型、工况、判据、数值和证据位置。pending 说明缺什么。确实不适用才填 na，写 reason 和 reviewer，并保留工程师确认依据。
- 在本板 checkpoint 上加 `--sim-report 报告.json`，再用 `next --action release` 看 missing。未登记、失败、待验证会保留 sim 缺项。核对文件 SHA-256 和原始结果。工具只核格式与基线，不判断模型是否合适或覆盖是否完整。
- DRC 查设计规则，plan 的 simulation 只预演改图。两者都不能代替这里的电路验证。未解决项写明风险和补测办法，不能宣称已通过。
