# 交易日志与链适配交接

默认镜像运行 local。此时 confirmed 表示 PostgreSQL 事务成功，交易哈希、区块和链上事件留空。FISCO 使用专用镜像、独立数据库及签名进程。[四节点复现](integration.md)会调用真实的签名与回读接口。测试替身仅用于自动化回归。

## 3 号适配器与 4 号对账入口

- 生产适配器按 [Gateway](../../../backend/ledger_sync.py) 实现 submit 与 readback。由 2、3 号确认群组、合约地址和独立签名账户，后端从 users.account 取账户。应用层先核对机构和角色，再核对首版 owner。
- 数据库先写 processing 日志及本地待审记录。事务提交后由[对账进程](../../../chain/registry/sync.py)调用 reconcile(operation_id, gateway)，无需持有用户令牌。私钥只挂载给签名进程。
- submit 接收操作 ID、原文档 ID、版本、动作、签名账户与三项摘要。链上 ID 和原始摘要编码按[联调约定](../../联调约定.md)。返回交易哈希。若超时或无法连接，抛出 TimeoutError 或 ConnectionError。操作在网络调用前已标记 attempted，进程中断后只能回读。无交易哈希时按文档和版本、动作、签名账户查事件，不自动补发。
- readback 未确认时返回 None。确认时须校验网络、交易和 records 状态，读取 owner、active 和三项摘要，按链上顺序解码 Changed 事件。回读必须关联本次操作。批准 V2 需同时返回 V1 expired 与 V2 active。适配器不得把未验证的数据包装为成功回执。
- 回执不符时标记 failed 并保留待审或原状态。未决和失败操作阻止同文档后续写入。重复调用只对账，不重复发交易。若链端确认从未提交或交易最终失败，需人工核对后另行处置，当前不自动解锁。
- FISCO 下只允许 v1 业务接口提交写入。应用与对账进程在启动或处理队列时核对账本绑定，不能混用 local 库。使用独立数据库时应先启动应用初始化表和部署绑定，再启动对账进程。

## 查询待核对记录

```sql
SELECT id, doc_id, v, action, attempted, sync, reason, tx_hash, created_at
FROM ledger_operations
WHERE mode='fisco' AND sync<>'confirmed'
ORDER BY created_at;
```

在已配置对应链和数据库的专用容器内执行。三种模式任选其一。

```sh
python -m chain.registry.sync
python -m chain.registry.sync --watch 3
python -m chain.registry.sync --readback 操作ID
```

最后一条命令中的占位符须替换为上方 SQL 的 id。只读指只读链，成功后仍会更新数据库。尚未尝试发送的操作不能通过此入口提交。默认队列只处理 processing，单笔返回 unavailable 表示该轮跳过并保留状态。若 attempted=false，先检查权限、机构、库状态、原件和签名账户。若 attempted=true，只允许查询回执。确认内容不符时保留 failed，原因见 reason。核对原件与备份、交易和事件后，可指定 ID 再次回读。禁止手工改为 confirmed 或清零 attempted。数据库故障或绑定不符时进程会退出，恢复后再启动。

## 隔离测试

`python -m unittest tests.test_ledger_sync -v` 覆盖模拟账本无交易哈希、未配置账户拒绝写入、提交超时、重复回读、失败阻断与确认后生效。
