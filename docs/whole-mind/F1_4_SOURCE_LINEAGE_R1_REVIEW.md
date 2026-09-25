# F1-4 来源沿革：R1 定向修补交回

最终状态：第一小包“来源沿革”已完成并通过最终独立终审，PR #32 已合并；Dependency Integrity 与 CauseReceipt 尚未开始，F1-4 整体未完成；production durable Active blocked。Stage 2D 仍 INCOMPLETE，D-1C 延至 Move-in Gate。
本记录保留 R1 的原始复现、修补和差异审查历史；正式收尾仅更新状态与 PR/合并记录。

## 对象、复现和最小修补

- 原终审对象：`7f9b39a49cea0193774d05d75ec067cc4d0f8f1a`，开始时工位 clean。
  分支仍为 `agent/whole-mind-f1-4-source-lineage-20260926`，main 未修改。
- 既有累计 patch SHA256 与终审报告一致：
  `6c0e981241fbd5e7f5ca8758e6349fe8c7f1c76bbe961c61135be55ae07ce6e2`。
- 复用既有受支持 Python 3.12.14、SQLite 3.53.1 和固定依赖环境，不安装、
  降级或联网补依赖。先阅读附件脚本，再在完整迁移的临时 Home 库运行，
  使用实际 `/turns -> A2 -> A1` create_pair 夹具，无私人数据。
- `recursive_triggers=0`，foreign keys/CHECK/全部触发器保持启用：原沿革
  同身份、同版本被 `INSERT OR REPLACE` 覆盖，gate 从 False 变 True。
  `outputs/r1/reproduce-before.log`，退出码 1（按探针约定表示复现）。
- 新增四个独立冲突子例：全部身份相同、仅 operation_id、仅
  `(original_evidence_id, lineage_version)`、仅 `(origin, source_event_id)`。
  原 0009 上全部失败，`regression-red.log`；每例用 savepoint 隔离。
- 第一次修补增加本表 BEFORE INSERT 冲突防护，`RAISE(ABORT)` 在隐式
  替换删除前拒绝以上三种业务唯一键冲突，不依赖 recursive_triggers。
- 独立差异预审进一步发现隐式 rowid 也是 REPLACE 冲突目标。主代理在
  中间提交 `9de7af7ba2e217ea8aad45973b6477e8669c8f21` 上复现：业务键
  均为新值时，rowid / _rowid_ / oid 三别名都能替换；`rowid-red.log`。
  该中间提交不作为最终交付通过版本。
- 最终把本表声明为 WITHOUT ROWID，消除额外隐藏冲突键；仍用原 TEXT
  operation_id 主键和业务唯一约束。沿革 owner 不依赖 rowid/lastrowid。
  未改连接配置、owner authority、用途/时间语义、版本/重放或其他表。

## 未发布迁移与兼容边界

本轮按终审指令允许的未发布 0009 测试夹具例外处理。现有施工记录明确
未正式启用，本工位（含忽略文件）的数据库文件清单未发现持久库；所有
本轮应用迁移的库均由 TemporaryDirectory 新建并清理。未访问其他工位的
数据库，也不据此宣称检查了机器上所有数据库。不存在需要保留而被本轮
重建/改写的已应用库；若后续发现此类库，必须停止并另行评估迁移。

0001–0008 的原始字节与历史已测清单一致，8/8 未改。迁移器与已登记
checksum 均未改写。旧日志和探针原件保留，不覆盖初始失败证据。

0009 原 checksum：
`49d93f1cae335145e7379ead9eda15d50ed7e68295ad91cbc80a6865132b03e5`。
最终 checksum：
`905c1271ecf0863967a46b0789beeced0c56cffb4967fb98d7463bf55c2a8708`。

新检出在 autocrlf=true/false 均为 LF，新 checksum 等于迁移读取值与临时库
登记值。刻意 CRLF 变体仍被拒绝。另从原 7f9b39a 的 SQL 重建旧临时库，
新代码升级明确因 checksum mismatch 拒绝，旧登记值与 schema 保持原样。
本轮不提供旧 0009 数据库静默兼容，也没有重标 checksum。

## 测试与被测版本

最终代码/SQL/测试提交：`b1ece2b08c6491792d5f3f55ff53c422ddb307dc`。
定向与迁移先在内容相同的工作文件运行后提交；恢复与检出证明在该 clean
提交运行。最终交回 HEAD 在 `outputs/r1/git-state.json`，其后仅文档整理。

| 本轮验证 | 结果 | outputs/r1 下原始日志 |
|---|---|---|
| 原始完整库复现 | 退出 1，gate False→True | reproduce-before.log |
| 三业务唯一键及同身份红例 | 4 个子例均失败 | regression-red.log |
| 隐式 rowid 绕过红例 | 3 个别名均失败 | rowid-red.log |
| 最终原探针 | 退出 0，替换拒绝 | reproduce-final.log |
| 来源沿革/A1/模式/3B/进程定向 | 153/153，16.759s，无 skip | targeted-final.log |
| 迁移与 Subject | 49/49，1.931s，无 skip | migration-final.log |
| 恢复定向（含真实 age 加密恢复） | 19/19，22.666s，无 skip | recovery-final.log |
| 双配置新检出、登记值、checksum 负例 | 通过 | checkout-final.log |

新回归检查拒绝后原始行、历史、版本、source pin、用途和时间范围不变；
同请求重放仍返回原记录、不同载荷冲突、合法新沿革可追加。既有并发
收敛和竞争版本测试重跑通过。真实加密恢复后再次验证 INSERT 防护仍生效，
三个隐藏列不存在，历史/旧 gate/替代来源和恢复审计保持正确。

复现命令（施工工位根目录，保留日志时用新的文件名，勿覆盖旧证据）：

```powershell
& ./outputs/r1/REPRODUCE.ps1 probe
& ./outputs/r1/REPRODUCE.ps1 targeted
& ./outputs/r1/REPRODUCE.ps1 migration
& ./outputs/r1/REPRODUCE.ps1 checkout
& ./outputs/r1/REPRODUCE.ps1 recovery
```

本轮不重跑完整后端或前端构建：应用 Python、API/前端、全局连接和恢复
算法未变；SQL 仅收窄新表的覆盖写权限，相关迁移、并发、模式、真实恢复
与 canonical schema 审计均已定向验证。旧 620/620 仅属于原
`a0b602aa710d81c4b4836a0ba94db24c8a4ae615`，**不是本次修补全量通过**。

## 独立差异复核与交付

只读代理未运行测试或改动文件，仅审查 R1 差异与主代理执行日志；审查
覆盖包含其发现的 rowid 漏项。最终复核结论归档于
`outputs/r1/independent-review.txt`，不代表第一包或 F1-4 获正式批准。

代理已复核 `b1ece2b08c6491792d5f3f55ff53c422ddb307dc` 和最终日志，
确认 R1 原始 REPLACE 绕过及隐式 rowid 路径均已修复，本次差异范围内
无剩余可操作代码 finding。旧库 checksum 负例只实际覆盖原 7f9b39a，
未单独对中间 9de7af7 建库验证；不扩大这一证据声明。

修补 diff 为 `outputs/r1/F1-4-source-lineage-R1.patch`，范围为原终审 HEAD
至最终 HEAD；对应 `changed-files.txt`、`diff-stat.txt`、`git-state.json`。
应用/测试原始字节证据在 `tested-state.json`、`byte-comparison-final.json`
及 `final-vs-tested.json`。不打包工作区、数据库、.env、密钥或依赖目录。

跟踪文件仅修改：0009、test_source_lineage.py、test_recovery_service.py，
以及 PROJECT_STATUS.md、原来源沿革审查记录的历史标记、本 R1 记录。
其他工位和历史材料保留。production Active blocked，第二包未开始。
