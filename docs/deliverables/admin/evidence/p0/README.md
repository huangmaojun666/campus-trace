# 7 号 P0 联调截图

2026 年 12 月 20 日，管理端 [0aeb064](https://github.com/huangmaojun666/campus-trace/commit/0aeb064) 联调留存 20 张原图。复现环境见[管理端验收](../../README.md)，选图和讲解见[答辩材料](../../defense.md)。场景使用虚构制度和隔离测试账号。文档编号、交易哈希、区块高度及请求编号以每次运行的实际值为准。

## 联合环境中的换版与异常

[联合候选 ed37cca](https://github.com/huangmaojun666/campus-trace/tree/ed37cca) 使用 PostgreSQL、本地模拟账本和原文摘录。奖学金办法用于核对新旧答案，实训教室预约规定用于验证并发、驳回和废止。片段变化另用一份测试文档。

| 截图 | 核对要点 |
| --- | --- |
| [01 学生查看 V1](student/v1-source.png) | 第 1 段写明专业前 10%，来源为 V1。 |
| [02 学生重新提问](student/v2-answer.png) | V2 审批生效后，回答改为前 8%，引用区只列出 V2。 |
| [03 非空知识库](admin/01-nonempty-kb.png) | 删除被拒绝，页面提示可停用知识库并保留请求编号。 |
| [04 并发换版](admin/02-revision-conflict.png) | V1 已生效，V2 待审核。重复提交触发冲突，页面提示核对最新版本。 |
| [05 V2 被驳回](admin/03-rejected-v2.png) | 最新版为 V2，当前生效版仍为 V1。 |
| [06 废止 V1](admin/04-revoked-v1.png) | V1 已废止，V2 仍为已驳回。右侧记录两次操作。 |
| [07 仅改动片段](admin/m7-tamper.png) | 原文件摘要通过，分块根及第 1 段证明未通过，页面提示不可作为可信依据。 |

## 单机双机构四节点环境

[四节点环境 cead68b](https://github.com/huangmaojun666/campus-trace/tree/cead68b) 独立部署了 FISCO BCOS Air 和测试合约。图中使用另一份奖学金办法。核对时看核验抽屉的账本类型、来源段号及同一笔交易的哈希。页面顶部的“本地模拟不代表真实联盟链”是通用提示。

| 截图 | 核对要点 |
| --- | --- |
| [08 版本事件](registry/m7-air-events.png) | V2 已生效、V1 已替换，两项事件均指向区块 #7。 |
| [09 核验 V2](registry/m7-air-check.png) | 账本为 FISCO BCOS，第 1 段含前 8%，文件、分块、发布信息、身份和审核均通过。 |
| [10 第 2 段证明](registry/m7-air-proof.png) | 定位申请材料条文，查看左右兄弟节点与证明根。 |
| [11 管理端交易回执](registry/m7-air-receipt.png) | 同一笔交易先记录 V1 已替换，再记录 V2 通过。 |
| [12 学生来源详情](registry/m7-air-student.png) | V2 第 2 段与图 10 一致。页面下方回执与图 11 的交易哈希相同，发起人显示为审核员。 |
| [13 链浏览器](registry/m7-air-block.png) | 按哈希查询同一笔回执，核对区块高度与两条合约事件。 |
| [14 节点状态](registry/m7-air-nodes.png) | 教务处和学生处各两个节点，四个节点均在线，高度均为 7，每个节点有三个连接。 |
| [15 核验暂不可用](registry/m7-air-outage.png) | 测试服务无法读取证书时，核验抽屉清除先前的成功结果，提供请求编号与重试。 |
| [16 链浏览器暂不可用](registry/m7-air-failure.png) | 同一故障下链浏览器提示无法核验，保留重试入口。 |
| [17 手机核验](registry/m7-air-mobile.png) | 390 像素宽度下查看核验状态、片段切换及证明路径。 |

## A/B 预试和 C 组失败处理

实验服务在联合环境运行。A/B 覆盖 36 题、两组、三轮，共 216 条记录。此处验证页面和 CSV 的一致性，正式三组测量仍需接通 C 组。

| 截图 | 核对要点 |
| --- | --- |
| [18 版本更新场景](experiments/m7-exp-version.png) | 同题 V01、第 2 轮，A 同时引用两版，B 只引用 V2。分组表分别标明样本数和引用数。 |
| [19 手机实验页](experiments/m7-exp-mobile.png) | 同一条样本按组纵向排列，保留轮次、预期答案和导出入口。 |
| [20 含 C 组的任务失败](experiments/m7-exp-failed.png) | 实验服务尚未接入真实链。0/324 是任务进度，不能当作正确率。失败任务没有导出入口。 |
