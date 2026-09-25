# F1-4 第一小包：来源沿革施工与审查记录

最终状态：第一小包“来源沿革”已完成并通过最终独立终审，PR #32 已合并；Dependency Integrity 与 CauseReceipt 尚未开始，F1-4 整体未完成；production durable Active blocked。Stage 2D 仍 INCOMPLETE，D-1C 延至 Move-in Gate。下方施工期状态和审查记录保留当时结论，不覆盖原始问题与修复轨迹。

> 后续终审 R1（REPLACE 不可变保护）及当前交回证据见
> [R1 定向修补记录](F1_4_SOURCE_LINEAGE_R1_REVIEW.md)。以下测试数字、checksum
> 和 outputs 根目录交付材料是原 7f9b39a 阶段历史证据，不代表 R1 修补后版本。

## 基线与计划

- 2026-09-26 通过 GitHub main 与 `git fetch github main` 双重核对基线
  `c61f85b95e964b60a40a086b26ab56a2a8d36bbe`，未发现前进。
- 独立工位 `.worktrees/f1-4-source-lineage`，分支
  `agent/whole-mind-f1-4-source-lineage-20260926`；不修改原工位及 main。
- 在 Raw Evidence / Validity owner 内增加不可变、版本固定的来源沿革。
  新消息不自动替代旧消息；指纹是内容版本，Home 收藏等 version 不是。
- 新增限制按明确用途和半开时间区间检查；旧无用途 API 对任何沿革限制
  保守拒绝（包括尚未生效的限制），不声称它支持范围选择。历史读回携带
  限制说明，不是当前使用授权，也不新增展示/隐私权限。
- 默认组合没有来源修订/分支 authority。受控测试 authority 只由服务器
  组合注入，逐操作解析精确批准载荷；无 HTTP/管理入口、无默认配置开关。
  Home 现有真实撤回继续由 A1 source reader/validity events 验证。
- 新沿革接受拥有独立短事务；源隔离提交后才报告拒绝，不嵌入可能被调用者
  回滚的事务。供最终接受边界组合的当前检查返回显式结果，不以异常回滚
  拒绝证据；不创建任何主观目标写入或通用事务协调器。
- 新前向迁移；恢复清单严格升级版本，旧格式不静默放宽。先定向验证，
  再本地提交并执行所需后端完整回归；前端未变不重复构建。

## 范围和限制

没有生产编辑/分支操作，因此受控适配测试不等于这些生产能力已通过验收。
原型已有聊天撤回入口，与不新增撤回/已读后编辑/分支 UI 的目标有差异；
本包兼容真实状态，不删除旧入口、不改前端。

不实现 Dependency manifest/edge、直接后代隔离、递归依赖检查、语义复核、
CauseReceipt、原因独立性、Memory/Decision/Scene/Subjective Commit。
Stage 2D INCOMPLETE，D-1C 继续延至 Move-in Gate；没有私人数据、真实模型、
B2、5GB、VM 或 U 盘演练。无 push、PR 或合并。

第二包保留验收要求（本包不实施）：旧依据 A 失效 → 旧结论暂时受限 →
合法 owner 采用有效 B、明确排除 A，产生新版本与新的复核记录 → 新版本可
按其用途使用；旧 A 与旧结论的历史及受限区间保留。

## 实现选择与兼容边界

- `0009_evidence_source_lineage.sql` 只增添 Evidence 的沿革序号和本 owner
  的不可变沿革表。原始 source fingerprint、A1 validity version 与新的
  lineage version 分开。每条沿革固定原/替代 Evidence、source ref、owner、
  kind、内容指纹合同/值、validity/lineage 版本、范围和受控授权事件。
- 用途采用 F0 已有五类角色词汇；时间为 `[from_ms, until_ms)`，空 purpose
  明确表示所有用途。替代 Evidence 要求全局未受限且当前有效；本包不支持
  用受限替代物绕范围，也不声称在替代物上完成了跨域语义复核。
- 新逻辑操作要求精确旧版本；同一 operation 原载荷原授权重放只返回历史
  结果，不给当前使用权限。同一来源授权事件不能换 operation ID 重复登记。
- `require_current_use` 不再允许嵌入外层事务后以抛异常回滚隔离；已有生产
  路径没有这种调用。组合者用 `check_current_use` 显式结果，在最终短事务
  重新检查、拒绝目标写入并提交隔离。没有新增主观消费者或目标写入。
- 恢复 private manifest 和 authoritative recovery set 显式升到 v2，加入
  `whole_mind_source_lineage`，v1/未知版本/缺失或额外 class 仍严格拒绝。
  envelope、receipt、age 和 offsite 传输格式不改。旧 v1 包须使用其原先
  固定 revision/runtime 恢复，再经显式前向升级；新 runtime 不自动解释旧包，
  不在 startup 自动升级，也不以恢复动作启用 Active。
- 只有 `controlled_source_change_test_v1` 可用作新来源变化 origin。精确
  approval lookup 由服务器 constructor 注入，默认没有该 authority；测试
  adapter 仅在 tests 中，未接入 Home API、配置或任何管理命令。四种类型
  的测试不能证明真实生产编辑/分支源已存在或其权限已验收。

## 验证与交付证据

- 已复用并核验既有 Python 3.12.14、requirements 固定版本、11 个离线 wheel
  的 SHA256/安装内容和 age 1.3.2 工具证明，没有安装/降级依赖。
- 初轮 targeted 142 项仅旧迁移测试硬编码 `(7,8)` 失败；新迁移正确返回
  `(7,8,9)`，已更新其预期而不改旧迁移。第二轮 targeted 147/147 通过，
  22.807 秒；日志 `outputs/targeted-second.log`。随后新增历史重放保护测试。
- 完整命令/环境见本工位 `outputs/REPRODUCE.ps1`。恢复 targeted 需要已提交
  且 clean 的真实 runtime revision；后端 full 只在定向与复核收敛后运行。
- 最终证据如下。后端完整回归只运行一次；前端、依赖、模型、生产入口和
  F1-3B admission/flags 实现未变，没有重复前端全量测试或构建。

| 验证 | 结果 | 提交与日志（工位根目录相对路径） |
|---|---|---|
| 来源沿革/A1/模式/3B/进程定向 | 151/151，22.721s | 内容随后冻结于 `85077e7287f2f952a73b0e3f2963aff222d8156b`；`outputs/targeted-P2-fixed.log` |
| 迁移与 Subject 回归 | 49/49，2.703s | 测试预期随后冻结于 `a0b602aa710d81c4b4836a0ba94db24c8a4ae615`；`outputs/migration-final.log` |
| 完整后端回归 | 620/620，1578.048s，无 skip，仅一次 | clean `a0b602aa710d81c4b4836a0ba94db24c8a4ae615`；`outputs/backend-final.log` |
| 换行修复后恢复定向 | 19/19，24.346s | clean `54fb60c22fe422ccee51770150022bd725fafbf4`；`outputs/recovery-final.log` |
| 新检出/校验和/负例 | 通过 true/false 两种 autocrlf | 同上 `54fb60c`；`outputs/checkout-final.log`、`outputs/verify_lineage_checkout.py` |
| 应用/测试原始字节比较 | 117 文件，0 差异 | full SHA→`54fb60c`，`outputs/byte-comparison.json`；最终 HEAD 再核对 |

上述测试实际执行命令（在本独立工位根目录；脚本固定既有解释器、依赖
site、age 和 PYTHONPATH，无安装步骤）：

```powershell
& ./outputs/REPRODUCE.ps1 targeted *> ./outputs/targeted-P2-fixed.log
& ./outputs/REPRODUCE.ps1 migration *> ./outputs/migration-final.log
& ./outputs/REPRODUCE.ps1 backend *> ./outputs/backend-final.log
& ./outputs/REPRODUCE.ps1 checkout *> ./outputs/checkout-final.log
& ./outputs/REPRODUCE.ps1 recovery *> ./outputs/recovery-final.log
```

最终 HEAD 与 `git status --short` 见 `outputs/git-state.txt`，避免在本记录
所属提交里制造自指 SHA。基线至最终 HEAD 的完整累计材料：
`outputs/changed-files.txt`、`outputs/diff-stat.txt`、
`outputs/F1-4-source-lineage.patch`。不是只导出 P2 后的修补。

最终 HEAD 相对完整后端被测 `a0b602a` **不只是文档变化**：还包含
`.gitattributes` 对新增 0009 的一条 LF 规则；其余仅本记录及
`PROJECT_STATUS.md`。应用、测试和 SQL 原始字节相同。相对恢复及 checksum
被测 `54fb60c` 则仅上述两份文档。逐文件差异见
`outputs/head-vs-tested.txt`，不以 Git 文本归一化替代字节比对。

只导出上述明确材料和受控测试/审查日志，不打包数据库、.env、凭据、
整个工位或依赖。原失败日志保留；日志检查未发现实际敏感凭据，故无需
用脱敏副本替换原件。测试中的错误、退出码和假凭据属于受控故障夹具。

## 独立审查过程

经用户明确授权，使用一个只读独立代理，未让它改代码/提交或访问私人数据。
初审 `76ba1bd7ae41a41d8bca8effe09195b8b5a08818` 及随后模式测试增量，发现
P2：历史 getter 的基础 head 与沿革 history 没有共用快照，可能返回矛盾
版本或把并发提交误报为损坏。接受此 finding；新增双连接屏障测试，在五个
读入口取得基础数据后令另一连接完成提交，原实现稳定失败（3 failures、
2 errors），日志 `outputs/review-P2-red.log`。

修复只为 owner 历史读取增加共享 deferred read snapshot，复用已有事务，
不提交/回滚调用者事务；最终接受仍用原 IMMEDIATE 事务。相同测试转绿，
`outputs/review-P2-green.log`；补齐调用者事务保留与自身失败清理测试。
定向 151/151 通过，22.721 秒，`outputs/targeted-P2-fixed.log`。

审查明确：/turns→A2→A1 为真实路径，但四类新来源变化是受控模拟；当前
最终接受测试证明 gate 重检，不是尚不存在的主观目标写入消费者验收。
同一代理已复核关闭 P2，并复核迁移测试增量；截至 `a0b602a` 无剩余
actionable finding。原始结论和夹具限制汇总在 `outputs/independent-review.txt`。
代理只读审查代码与日志，未自行执行测试；这不是用户终审批准或 F1-4 验收。

## 交付检出字节修复

完整回归运行期间，只读交付预检发现 0009 工作文件为 LF，但未固定属性的
新 Git 检出会变 CRLF，原始 checksum 不同。复现保存在
`outputs/eol-preflight.json`。完整回归期间不改文件；其完成后仅提交一条
路径属性 `backend/app/db/migrations/0009_evidence_source_lineage.sql text eol=lf`。

同一独立代理确认这是本包必要的窄修复。新检出在 autocrlf=true/false 下
均等于 LF 工作字节和临时库登记值
`49d93f1cae335145e7379ead9eda15d50ed7e68295ad91cbc80a6865132b03e5`；
`load_migrations()` 读回一致，升级幂等，刻意换成 CRLF 仍被 checksum 校验拒绝。
旧 0001–0008 未改，未归一化或重写已登记 checksum。已有 CRLF 版 0009
数据库不会被自动兼容；旧迁移的历史跨平台换行限制也未在本包修复。

代理已对 `54fb60c22fe422ccee51770150022bd725fafbf4` 的实现、双配置检出、
checksum 正反例、117 文件零字节差异和最终恢复 19/19 复核，关闭该 finding，
没有剩余 actionable finding。后续仅文档整理；这仍不是终审批准。

因此不重复完整后端：代码/测试/SQL 字节未变，已对属性修复取得独立的新
检出和恢复定向证据。收尾仅保存文档和累计材料；不进入第二包。
