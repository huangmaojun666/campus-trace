# 实验模块交付与复核

- [实验设计](../../实验设计.md)说明八类样本、判分和信任假设。[接口示例](../../实验接口示例.md)说明预检、启动、查询和存档恢复。
- [新版题库](../../../experiments/cases-v2.csv)和[结果表头](../../../experiments/results-template.csv)随仓库分发。实验输出按批次保存在本机，仓库不预置测量结果。
- [执行器](../../../experiments/core.py)准备隔离数据，[评分程序](../../../experiments/scoring.py)汇总结果，[实验链适配器](../../../experiments/chain_ledger.py)读取真实回执。
- [后端回归测试](../../../tests/test_experiments.py)覆盖权限、会话模型选择、独立存证对照、存档恢复和服务中断。

## 离线复核

在项目根目录、已安装依赖的 Python 环境下运行以下命令。第二条命令中的批次目录需要替换为本机已完成批次。两条命令都不发起生成模型请求。

    python -m experiments.review_cases --cases experiments/cases-v2.csv
    python -m experiments.score_results experiments/runs/BATCH_ID/results.csv --cases experiments/cases-v2.csv

复核时保留失败记录。对同一题号和轮次，依次检查候选、校验原因、实际输入、回答及引用。若参数不同，请在报告中说明差异，并只比较共同方法和场景。
