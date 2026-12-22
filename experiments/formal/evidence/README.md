# 正式实验证据（待生成）

本目录用于存放正式测量输出，**当前没有正式结果**。正式实验受 pgvector/模型、C 组真实链和 9 号复核等前置条件阻塞，不能使用预试或离线摘录结果填充。

依赖就绪后按 [`../README.md`](../README.md) 运行，至少生成：

- `results.csv`：32 列逐题逐轮结果；
- `summary.json`：配置、错误/超时、预热、配对差与分组指标；
- `charts/*.svg`：三张 SVG 图；
- `cases-review.json`：题库独立复核结果；
- `merkle-proof.json`：独立实验合约下三段文件的 Merkle 路径与篡改失败证据（C 组依赖）；
- `run-metadata.md`：代码提交、模型修订、数据库扩展、链合约与执行时间等不可变环境信息。
