# F1-4 第一小包：来源沿革施工与审查记录

状态：NOT APPROVED；第一小包待独立代码审查；F1-4 未完成；production Active blocked。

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
- 施工中；最终测试、被测提交、HEAD 差异及独立审查结论待补。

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
初审无其他 actionable finding；P2 修复交回同一代理复核，结论待补。
