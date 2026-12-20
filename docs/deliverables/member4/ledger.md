# 交易日志与链适配交接

当前服务只开放 local。启动保护仍在 backend/main.py，真实链须使用独立数据库。测试替身只在 tests/test_ledger_sync.py 中出现。local 的 confirmed 表示 PostgreSQL 事务成功，tx_hash、区块号和事件保持空值。

## 3 号适配器与 4 号对账入口

- 生产适配器按 [Gateway](../../../backend/ledger_sync.py) 实现 submit 与 readback。由 2、3 号确认群组、合约地址和独立签名账户，后端从 users.account 取账户。应用层先核对机构和角色，再核对首版 owner。
- 数据库先写 processing 日志及本地待审记录。事务提交后由接入方的任务进程调用 reconcile(operation_id, gateway)，无需持有用户令牌，严禁从客户端接收私钥。当前尚无生产任务进程或 SDK。
- submit 接收操作 ID、原文档 ID、版本、动作、签名账户与三项摘要。链上 ID 和原始摘要编码按[联调约定](../../联调约定.md)。返回交易哈希。若超时或无法连接，抛出 TimeoutError 或 ConnectionError。操作在网络调用前已标记 attempted，进程中断后只能回读。无交易哈希时按文档和版本、动作、签名账户查事件，不自动补发。
- readback 未确认时返回 None。确认时须校验网络、交易和 records 状态，读取 owner、active 和三项摘要，按链上顺序解码 Changed 事件。回读必须关联本次操作。批准 V2 需同时返回 V1 expired 与 V2 active。适配器不得把未验证的数据包装为成功回执。
- 回执不符时标记 failed 并保留待审或原状态。未决和失败操作阻止同文档后续写入。重复调用只对账，不重复发交易。若链端确认从未提交或交易最终失败，需人工核对后另行处置，当前不自动解锁。
- 正式启用还需 3 号实时验证入口、2 号查询服务、隔离群组与跨节点回读证据，关闭旧接口写入并完成故障演练后再移除启动保护。

## 查询待核对记录

```sql
SELECT id, doc_id, v, action, attempted, sync, reason, tx_hash, created_at
FROM ledger_operations
WHERE mode='fisco' AND sync<>'confirmed'
ORDER BY created_at;
```

## 隔离测试

`python -m unittest tests.test_ledger_sync -v` 覆盖模拟账本无交易哈希、未配置账户拒绝写入、提交超时、重复回读、失败阻断与确认后生效。
