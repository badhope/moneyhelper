# 评测基线

`ai_finance_eval.py` 用真实模型跑题库，输出每题是否「调对工具 / 数字来自库 / 缺数据时诚实」。

- 夜间工作流 `eval-nightly`（02:00 CST）跑一次，结果作为 artifact `eval-latest` 保留 30 天。
- `baseline.json` 是回归门禁：基线里通过的题这次失败即回归，`--tolerance` 可放行少量波动。
- 首次启用：把一次可信的 `eval-latest.json` 提交为 `baseline.json`；当前为空基线（不设门禁），避免用未验证的分数卡住后续提交。
