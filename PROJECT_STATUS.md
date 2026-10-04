# Mori & Silas｜项目状态

> 最后更新：2026-10-04
> 当前施工：F1 有限工程 COMPLETE；F2-1/F2-2/F2-3/F2-4 均已合并，F2｜Memory + Recall + Current Context 的有限工程范围 COMPLETE；当前 main 为 `0c8006641676339fdb5f26dcd6ab0bcba629cfef`。本轮只做 F2 合并后纯文档收口，不改运行代码、不重跑测试；F3 尚未开始。production durable Active BLOCKED；Stage 2D INCOMPLETE，D-1C deferred to Move-in Gate。C1 冻结、不作当前运行退路；旧第39/46轮自然失权首因仍 UNKNOWN。
> 文档用途：记录当前施工位置、下一步和已确认的关键约束。  
> 阶段 2 数据层设计见 `docs/stage-2-server-data-design.md`。
> 阶段 2B-2 设置契约见 `docs/stage-2b2-sync-settings-contract.md`。
> 阶段 2B-3 前端接入契约见 `docs/stage-2b3-frontend-repository-contract.md`。
> 阶段 2B-3B 消息权威切换契约见 `docs/stage-2b3b-message-authority-contract.md`。
> Whole Mind F0 normative package 见 `docs/whole-mind/F0_*.md`。
> 跨阶段工程能力与技术边界见 `docs/ENGINEERING_FOUNDATION.md`。
> 长期成长路线见 `docs/ROADMAP.md`；F2-4 已由 PR #43 合入 main，本轮仅做合并后状态收口。下一主线为 F3 开工前 challenge review；在该 review 完成前不开始 F3 代码施工，也不开放生产。

## 现在在哪

2026-10-04 PR #43 已合并：F2-4 `bounded current context and recall-backed replies` 已写入 main，merge commit 为 `0c8006641676339fdb5f26dcd6ab0bcba629cfef`。本轮仅做合并后状态文档收口；不修改 runtime／SQL／migration／tests／依赖／限额，不重跑测试，也不启用 production Active。F2-1、F2-2、F2-3、F2-4 均已在 main，至此 **F2｜Memory + Recall + Current Context 的有限工程范围 COMPLETE**；这不是生产许可，也不把旧 UNKNOWN、冻结实验或 Move-in Gate 风险改写为已解决。F3 尚未开始，下一步先做 F3 开工前 challenge review。

2026-10-04 外部终审通过：已审 HEAD `d27253db132d4348e5e5f34d26aa7e55a5d6e1be`，四项 P2 已闭合。原 `140a2f5132902f95e396ed8912cde9e5407e5ef4` 的 450 run /449 pass /1 ERROR 保留；`e842261f173abe0d4495f8be5a9c87b58729598b` 精确续验 715/715。两版本 backend tree 同为 `04f2290170eaee8f161c7fd313fa355ee7ce6087`，449 与715不相交，覆盖现行1164个唯一ID；这是同一实现的分段成功证据，**不是一次连续进程的1164/1164完整回归**。8个冻结实验单列原状态／未运行，不计通过或skip。pinned旧版真实恢复、当前入口隔离与历史兼容已有对应证据；旧自然失权UNKNOWN不因新成功倒推关闭。详见 [唯一实施与审查记录](docs/whole-mind/F2_4_CONTEXT_REVIEW.md) 末节。

该段记录的是 PR #43 合并前的终审停点；现已由上方合并后状态覆盖。F2-4 在其获准的受控工程范围内 COMPLETE，F2 有限工程范围随之收口；原分段测试口径、旧失败／ERROR／冻结实验和 UNKNOWN 仍按各自版本保留，不因合并而重写。

### 历史检查点（保留当时版本、失败与停止状态）

2026-10-03 最新续工交回：原clean `b6806b9053f949ee4a9efd2c07f75863960128cf` 至冻结 `5d78a2be5a5e916a01cef2fbe2665d20833cb077`。完成同Scene/原预算根G0→S0→G1、已供给正文丢失后的付费精确再取、完整产生关系消费者、v13严格近期披露清单/独立审计、8个真实退出断点及pinned v11/v12真实age恢复/quarantine。一次只读预审2 Medium先红后窄修、同代理限定复核关闭；21/21与4/4等相互重叠，详见唯一记录。最后runtime `1ebeb2c`，之后仅测试。0001–0028、F0、前端和生产配置本次续工不改。

冻结完整后端一次有效运行4421.959秒：**982 run /34 failure /12 error /1 skipped，不是全绿**。近期披露96轮在0-based45失败：pulse_lost=true、grant未到期、Home仍pending，controlled/settled46但Home Silas45；完整31项输入一致，当前回复未接受、已消费保留。底层心跳首异常未记录，原因UNKNOWN，不能推定锁争用。按最新授权§2.4停止，不重复96/146、不改超时、不补跑全量。迁移/恢复夹具静态建议未应用；9个offsite导入ERROR及未配置pinned-v10的skip未补验；冻结C1冷失败与旧0019 seed失败分别保持OPEN。原146、24+2、mixed32等本轮通过不覆盖96失败。首次完整runner缺Windows spawn保护的中止日志单列保留，不算完成的全量；外部脚本修正和同SHA单项spawn1/1后才开始有效冻结运行。

之后仅本文件及 `docs/whole-mind/F2_4_CONTEXT_REVIEW.md` 记录真实停点，并导出累计/续工patch、所有原始红绿/错误日志、预审/停点跟进及清单哈希。**剩余B1/B2未获完整验收，待外部复核**，不是F2-4 COMPLETE。未push/PR/merge/启用生产。下方各次“待审/停止/未完成”均保留当时版本归属。

2026-10-03 续工停止点：原 clean `29582f88` 至冻结实现/测试 `571fae12ab08f66121b52987f03b949873214c0a`，最后定向 **17 run /16 pass /1 FAIL（166.977秒）**。历史读回5项及严格覆盖11项通过；相同近期窗口成本用例在第39轮 `pulse_lost=true`、拒绝新回复，前38条 Context 接受事实保留。更早独立诊断在第25轮失败；局部复用仅推迟失败，不能算门槛通过。心跳底层异常未直接捕获，写锁争用只是结合热路径/时序的推断。按续工授权§6.2停止扩展，不改额度/lease、不继续完整恢复或全量。逐调用用途、G0→S0→G1小样本和有限同Scene继续有分版本证据，但已供给页丢失后的付费再取、完整严格审计/恢复、整体工作上界、整包预审尚未完成。前向0024–0028已留非空升级/回滚证据，0001–0023原字节不改；本次未修改F0。之后仅本文件与唯一审查记录收尾，交回累计/限定patch、全部本轮红绿日志和局部只读复核，不将早期成本通过/24+2重启或原39/39冒充最终版本全绿。**B1/B2 PARTIAL / NOT APPROVED**，无push/PR/merge/生产启用。下方“B2未授权”等仍为历史时点。

2026-10-03 V2/V3 限定交回：从 clean `1e710d39` 原工位续验。前向0023仅接受有权来源协议明确的 basis-only classification，旧 revision/quarantine 不改标，正式事实/Memory/Decision/Action门禁不恢复；0001–0022未改。真实红测后修补同事务重复前像读取，以及已处理历史反复占128待处理上限；不增加预算、lease或图限额。最终冻结 `49e321a90043efad911266ace057332a10b85730` **39/39 / 248.445秒**：包含24+2和96+2真实新进程同库续聊、32轮长短混合/连发、独立完整后缀oracle、真实限制/仅依据更正/旧协议覆盖、129已处理历史与129真正待同步lineage分页，以及V1原保护。第96轮读回值约18.9MB，存在全局扫描，不能声称O(1)或无限历史可用。一次只读限定预审的超时日志P2已修并限定复核关闭；未确认其余新P1/P2。旧红测、夹具错误、成本失败及原C1失败按版本保留，不拼接成绩。完整新owner恢复、持久profile绑定、G1/B2仍未闭合；mandatory ContextCheckAudit没有禁用。仅本地提交，之后只更新本文件与唯一审查记录；不跑全后端，不push/PR/merge，不启用生产。**候选待外部复核 / NOT APPROVED**。详见 [唯一实施记录](docs/whole-mind/F2_4_CONTEXT_REVIEW.md) 最后一节。

2026-10-02 RD-V1-1/2 限定修补：原 `85ffeeaf` 两条真实 Home 红测均复现。新增前向 0022，0001–0021 字节不改；旧弱 coverage/edges 保留但不作为严格接受基础。同连接、同事务、只读真实 owner 回调强制核对首次覆盖，先父后子；旧 A1 quarantine 按真实事件保守投影。最终 `98665ec49daf6d4fc91985a4f968e985367e22f9` V1 定向 **22/22**；相邻 Evidence/Scene 回归 **36/36 @ 3360f6e**，其后只有测试补证、无 runtime/SQL 改动。不相加为一次全量。一次限定只读复核未确认新可达绕过，证据补强及限制见唯一审查记录；原失败、夹具失败、重复加载测试的历史均保留。无 V2/V3 长聊/重启规模、完整恢复或全后端结论，候选仍 **NOT APPROVED / 待外部复核**。未 push/PR/merge/启用生产。

2026-10-02 F2-4 近期阅读限定候选：按获准窄合同差异建立 G0 试验路径、0021 与小样本 V1；不调用 C1。一次只读预审发现两个 blocker、两个 high 和一项 oracle 缺口。Home 限制投影错绑、收藏混入身份变更已先红后修，`5df4f3f` 为 9/9 定向；`170b764` 新增的两个真实负例仍 FAIL：owner 拒绝缺失旧来源，但直接 SQL 首插 coverage 清除了 pending；迁移前 Evidence quarantine 在升级后仍进入实际 G0 wire。按授权 V1 停止条件交回，不以旧绿数覆盖失败。V2/V3、长聊/进程重启和完整恢复未验证；未跑全量、未 push/PR/merge/启用生产。详见 [唯一实施记录](docs/whole-mind/F2_4_CONTEXT_REVIEW.md) 新增末节。下方历次状态保留历史归属，不覆盖本条。

2026-10-02 F2-3 FINAL-R1/R2 限定交回：在原送审 `92c7d33` 运行代码上，以测试提交 `eca4e586` 真实 Home create→合法 revise→historical Recall 同页供给 v1/v2，记录 v1 成功/v2 绑定错误的 1 FAIL。FINAL-R1 仅改 resolver 的 class＋ID＋version 唯一关联，保留 owner 再读及严格内容/出处比较。FINAL-R2 test-only 指定 clean 的 v9 工位 `191cc679`（与 F2-1 合并 `b0515019` 同树），真实 age 恢复→0018 升级→Home startup 零派发/quarantine/历史保持与严格审计通过；不再跳过。首轮新断言时机错误保留为 5 run/4 pass/1 FAIL；修正后 `edfbb354` 为 5/5。相关回归同提交 42 run/41 pass/1 FAIL：旧非聊天夹具跨真实预算窗口后合法 accepted，与预期同窗不足不符；仅固定该夹具可信预算时钟，不改 runtime/额度，`2880da15ecd4f8d69d491012b7c2eaea5dd61e2d` 六项限定补验 6/6（含前述五项重叠），不冒称新42/42。原预算193条真实入口及 v10/v11 恢复等在42项中通过。一次只读限定复核及该夹具差异跟进无剩余必须修补项；本轮仅一处运行代码修改、三个测试文件与两份文档，无 SQL/迁移/F0/生产配置变化。旧855 run/845 pass/9 loader errors/1 skip与176/176仍只属c739；原“v9夹具无关”表述过宽，该夹具最新迁移断言受本包影响，现已单独补证。未重跑全量；之后仅文档收尾，交回限定及累计patch/红绿日志/哈希。仍 **NOT APPROVED / 待外部限定复核**，未 push/PR/merge/启用生产或开始F2-4/F3。

2026-10-02 F2-3 本地交回：原 193 条搜索门槛失败及局部预审历史保留；按限定续工授权修正有界多批搜索、完整 wire 与付费 resolver，在原预算不变下完成真实 Home/非聊天受控入口、Memory/Evidence/正式回复三类来源、0018/v11 与恢复。一次整包只读预审的六项 P2 已经真实红测、窄修及同一代理限定复核关闭。最后 runtime 修补 `658db6f0de17d4a0f42c21043505b03506b83e6b` 定向 20/20；测试补强后的冻结提交 `c739c3d2c4e5a537149662653d5546abe7c602fa` 定向 5/5，完整后端 **855 run / 845 pass / 9 loader import ERROR / 1 skipped**（3467.382 秒），不是全绿。九个 offsite 模块在全量执行上下文无法加载既有 cryptography/b2sdk 子模块；同一 SHA、解释器和依赖路径在现有普通受支持上下文仅补该九模块 **176/176**（1729.143 秒）。未安装或更换依赖、未重跑全量，不合成一次全绿。跳过的是旧 Formation v9 恢复夹具的硬编码相邻工位路径不存在，未改夹具掩盖；本包 current-v11 与 pinned-v10→v11 真实加密恢复已通过。两轮起止 SHA/clean 均一致，其后只更新本文件和唯一审查记录。累计 patch、原始红绿日志、预审/限定复核及逐版本差异随审查包交回；无 push/PR/merge/生产启用，仍 NOT APPROVED。详细范围和限制见 [F2_3_RECALL_REVIEW.md](docs/whole-mind/F2_3_RECALL_REVIEW.md)。

2026-09-30 F2-2 外部终审：原工位交回 HEAD `1307ffe2aaeaa8e66ce6e0feef35754bed9d55cc` 获准纯文档 PR 收尾；R1 FIXED / CLOSED，F2-2 APPROVED FOR PR CLOSEOUT、待合并，不代表 F2 整体完成或生产可用。R1 修补后证据仍只属于已测代码/测试 `111fa462ca94714acb5a6f20f36041c087c24998`：27/27 定向（含 3 个外部重复对照）及 148/148 相邻回归；R1 后未重跑完整后端。原 `0a9b6176984e8349c8203f1cb45616928179d1c9` 的 793 pass / 9 loader import errors 与同 SHA 单独 176/176 维持原归属，不能合成一次全绿。原 G3 阻点、预审 finding、R1 红测和夹具收敛失败均保留在下方历史与审查记录；本轮仅状态文档收尾，不修改代码或测试、不启用 production Active，PR 合并须 Mori 再授权。

2026-09-30 F2-2-R1 补充交回：已审 `194a9fe56e15c48aba0ef8b1de02132ce45a5b3d` 上原外部三项真实 Home 用例为 1 正对照通过、2 负例 FAIL，确认未选正文的实际输入被遗漏于后续依赖及用途检查。仅修 formation 的完整输入捕获和严格读回，正文部分选择独立保留，历史 previous/excluded 修订及 retire 权限不变。运行修补 `a14b59b465495eead96a5b8f939b4b15cc34df39`，测试夹具收敛后冻结 `111fa462ca94714acb5a6f20f36041c087c24998`：**27/27**（含 3 个外部重复对照，不当成额外独立用例）与 **148/148** 相邻回归，含真实加密恢复、进程退出、CR-R1。一次限定只读复核无新增 finding。未改 SQL/迁移、恢复布局、共享 Dependency/Cause 遍历、旧协议或预算；依据实际影响未重跑全后端，原 793 pass/9 loader errors 与 176/176 均保留其旧版本归属。首轮新增夹具字段错误、下一轮提前遇到既有后台窗口预算的失败日志亦保留，不冒充 R1 红测；未提高额度、删除输入或跳过检查。之后仅本文件与唯一审查记录更新，交回增量及累计 patch/原始日志/哈希，仍 NOT APPROVED；无 push/PR/merge 或生产启用。

2026-09-30 F2-2 本地交回：G3 非空旧库升级/回滚及原约束、G1/G2 全部通过后完成 B1/B2。一次只读预审的 1 P1 + 1 P2 经真实红测、窄修及同一代理限定复核关闭；最后运行修补 `a85efce2f28ec6995680398975b8ee0ab1c4fb8c` 定向 **35/35**。冻结 `0a9b6176984e8349c8203f1cb45616928179d1c9` 完整后端为 **802 run / 793 pass / 9 import ERROR**，不是全绿：提权执行上下文未能加载既有 cryptography/b2sdk 子模块。相同 SHA、解释器和依赖路径在普通受支持上下文可实际导入；仅对九个未加载模块补验 **176/176**，未安装或更换依赖，未重跑全量。两轮起止 SHA/clean 均不变，不拼成一次“969/969”。其后只本文件与唯一审查记录收口；旧失败日志及各版本证据完整保留。仍 NOT APPROVED / 待外部终审；未 push/PR/merge、未启用生产、未开始后续包。下条“尚待冻结”为当时历史状态。

2026-09-30 F2-2 本地验证中：原 G3 非空旧库迁移失败已保留；收到限定续工授权后，0017 配套重建原 Commit header / immediate child，G3 升级/回滚/原约束先通过，再完成 G1/G2 和原 B1/B2。两侧 Home 来源采用正式回复 authority/view，材料为真实有界中性原文组织，不是模型心理总结；自由认领沿原 Memory/Commit 与 Budget owner。v10 严格读回、真实退出、最大工作及本地加密恢复已定向验证。一次只读预审发现 1 P1 + 1 P2，真实红测后窄修，`d8463da77abe117970376161805161a8e0c2665a` 相关 **34/34**；完整后端尚待冻结执行，不引用旧 924/924。本包仍 NOT APPROVED，详见 [F2_2_MEMORY_FORMATION_REVIEW.md](docs/whole-mind/F2_2_MEMORY_FORMATION_REVIEW.md)。下方 F2-1“待合并”和历次“未批准”保留其历史版本归属，不覆盖上方当前状态。

2026-09-30 F2-1 外部终审通过：沈砚批准已审 `a0121be2881bcf961343862d6d1fcec006dbe214` / tree `25f1f3f688bea1e729ceae944aad3ef01f3b5388`，两项 P2 已关闭，无剩余阻断本次 PR 收尾的 blocker/high/medium。本轮只更新两份状态文档、推送现有分支并创建 PR；合并须 Mori 后续明确授权。924/924 仍只属于 `acd3634`，随后 fixture-only 4/4 属于 `716f0983`；不重跑或冒称新 HEAD 全量通过。下条“未批准/未推送”保留为当时交回历史，不覆盖本条现行状态。

2026-09-30 F2-1 B 交回：独立工位保留原 F1 施工材料。从固定 main 实施 Home-native Memory/Candidate owner、原 canonical Commit 的闭合 Memory 版本、当场与延后 typed continuation 两条入口、0016/v9 恢复；不造 Decision、不提高预算、不放宽生产门禁。非空 0015 真实 Commit/Decision/Action 历史升级门槛先通过，再扩大接线。一次只读预审的 2 P2 已真实复现、窄修并经限定复核关闭；`1005325b6202f86e68ab8c3f06a7f7a137ca5137` 定向 **33/33**。冻结 `acd3634796fd043c984ba40649ef6276de829dd2` 完整后端 **924/924**，无跳过，2586.155 秒，起止 SHA 与 clean 状态不变。其后仅补强损坏记录测试夹具（先恢复原 trigger 再验证 owner 拒绝），`716f0983d761949a796a6dcde379b1b309f87fea` 对应 **4/4**；runtime/SQL 与全量被测版相同，不将最终版本冒称重新全量通过。之后仅本文件与审查记录收口，见 [F2_1_MEMORY_CORE_REVIEW.md](docs/whole-mind/F2_1_MEMORY_CORE_REVIEW.md)。所有红测和主动停止的 partial 回归日志保留，不拼接总数。仍 **NOT APPROVED / 待外部终审**；无 push/PR/merge 或生产启用。下方 F1 各版本“待终审/未开始 F2/尚未合并”均是当时记录，不覆盖当前合并状态，也不将其旧测试总数算作本包结果。

2026-09-28 F1-9-R1 限定修补交回：在已审 `938f68949cffed0f07c7b7084b6aa9181e64fa5e`、原受支持环境与完整迁移临时 Home 中真实复现：16×100 ASCII 的内部来源材料 10721 bytes，而实际 wire 3854 + 输出预留 1000 = 4854 ≤ 原 10000 限额，却被读取 byte bound 拒绝。只将瞬时读取工程上限对齐既有 Scene Snapshot 上限，最终派发预算及全部来源/类型/权限绑定不变；未提高预算、删来源或跳过门禁。运行/测试提交 `76c95bab771b529cee7086de2a560cd25a92bbdc`：相关定向 **73/73**、原包未改见证 **2/2**（与定向见证重叠，不当作 75 个不同测试），含真实最大输入加密恢复；一次限定只读复核无剩余 blocker/high/medium。首次定向命令模块拼写错误的 65 pass + 1 import error 与原红测完整保留。下条原 **889/889 @ 8c8ada99** 和“其后仅文档”仅指原交回历史，不适用于本次 runtime 修补；没有重跑或冒称修后全量。当前 **NOT APPROVED / 待外部限定终审**；production durable Active blocked；Stage 2D INCOMPLETE，D-1C 延至 Move-in Gate；未 push/PR/merge，未开始 F2。

2026-09-28 F1-9 交回：从 PR #38 合并基线 `e6aaa199272526d10276c3163455985b5a29201d` 的独立工位完成一包 B1/B2。W4 迟到预算记账跨停用边界已红测确认并窄修；W1 只补瞬时受控来源读取/最终材料绑定，不实现 Memory Recall 或 F2。一次只读预审的 2 P2（材料解码上界、JSON 数字/布尔类型绑定）已复现、修补并限定复核关闭。最终运行/测试提交 `a5cd8db366ad8310b2733154c355ca51b27f961a` 的定向 47/47；冻结提交 `8c8ada990bbcdf984dcb30e6e8d5397ac52b6ec0` 的完整后端 **889/889**，无跳过，4728.413 秒，含真实进程退出与加密恢复。全量期间 SHA/工作区不变，其后仅本文件和审查记录更新；原 118 项中 1 error、各次红测/修补均保留，不拼接旧成绩。完整范围与证据见 [F1_9_COMPOSITION_ACCEPTANCE_REVIEW.md](docs/whole-mind/F1_9_COMPOSITION_ACCEPTANCE_REVIEW.md)。仍 NOT APPROVED / 待外部终审；未改 F0、0001–0015 或生产门禁；未 push/PR/merge，不宣称 F1 COMPLETE。下方 F1-8 “待 PR 合并”是历史交回状态，PR #38 已合并，不重写原证据。

2026-09-28 F1-8 外部终审通过：已审交回 HEAD `4da0501f65821831a710335eb2c326c944e9c686`，最终运行代码/测试提交 `7f7e16b4612faf116f306405c59672063c5c2949`。R1/R2 已关闭；原预审、红测及修补过程完整保留。旧 **851/851 @ f46923ee** 只属修补前完整后端；修补后 **41/41 + 59/59 @ 7f7e16b** 包含真实加密恢复相关路径，不冒称修后全量。本轮只更新本文件与 F1-8 审查记录，相对 `7f7e16b` 无 runtime/SQL/test 新变化；不重跑全量或前端。核对远端 main 仍为 `2e96e4242a8bb31e6ae823b728e46c5226dc425d` 后，授权推送原施工分支并创建 PR，**不自动合并**。当前为 APPROVED FOR MERGE CLOSEOUT / 待 PR 合并；production durable Active blocked；Stage 2D INCOMPLETE，D-1C deferred to Move-in Gate；F1-9 NOT STARTED。下方 NOT APPROVED、未推送等内容是当时的历史记录，不覆盖本次终审结论。

2026-09-28 F1-8 终审 R1/R2 定向修补：保留送审 `503cc54919c9d9b84035f13b58b6fde9d0937607` 和全部旧证据，在原工位、原支持环境完整迁移临时 Home 中确认两项问题。红测 `d6104de` 为 5 run / 2 pass / 1 failure / 2 errors；修补 `7f7e16b4612faf116f306405c59672063c5c2949` 的 Action 定向 **41/41**、关联回归 **59/59** 通过，含真实进程退出与加密恢复。只修最终 handoff 时间/租约一致性及单项分页拒绝；迁移、合同、预算额度未改。下条“runtime/SQL 与全量被测版一致”属于原送审历史，不适用于本次 runtime 修补；旧 851/851 不冒充修后全量。当前仍 NOT APPROVED / 待外部复核，production Active blocked；Stage 2D INCOMPLETE，D-1C 延至 Move-in Gate；不 push/PR/merge，不开始 F1-9。

2026-09-28 F1-8 交回：一次冻结完整后端 `f46923ee133a0aadaa86a3938ebbdd07e91fe4c0` **851/851**，无跳过。其后仅发现并修补受控 provider 测试夹具的 UTF-8 回执上界预检，保留真实 Home 红测；`70a3aaefa7e0310ac1ee3737714cefd01434aafb` 相关 **39/39**（含真实加密恢复），两文件限定复核无剩余 finding。业务 runtime/SQL 与全量被测版一致；不宣称最终 853/853，也不把全量之后的差异说成全部 docs-only。最终相对 `70a3aaef` 仅本文件及 F1-8 审查记录更新。完整累计 patch、逐版本差异、全部失败/修补证据和清单随本地审查包交回；仍 NOT APPROVED，等待外部终审，无 push/PR/merge/生产启用/F1-9。

2026-09-28 F1-8：从真实合并基线 `2e96e4242a8bb31e6ae823b728e46c5226dc425d` 继续原工位；donor 窄复核解除暂停，不引入 donor 代码或依赖。已实现受控双操作的 T1 接受、同链 T3 预算/交接、独立外侧落点及 Outcome/constraint 恢复；不是生活能力或生产激活。一次只读预审提出的 2 High、2 Medium 已保留红测并定向修补，同一代理限定复核关闭；迁移/SCN-R1 旧版本夹具失败同样保留。详细版本、验证与限制统一见 [F1_8_ACTION_RUNTIME_REVIEW.md](docs/whole-mind/F1_8_ACTION_RUNTIME_REVIEW.md)。F1-7 已由 PR #37 合入；下方待合并文字保留原版本历史，不覆盖当前状态。

2026-09-28 F1-7 外部终审通过：已审 HEAD `e59e4a041b93c772f8ef7a5d6e2fd64b58dfb214`，已测提交 `e444d8046dd988bbbc60f0084f90448e54b15250`，基线及本轮核对的远端 main 均为 `e45ecdf8fb9c7134f3673e4318a40c1b3ce1a3e7`。终审核对原审查包及 821/821 原始日志，并在独立精简环境补充验证 15/15；后者不代替受支持 Home 全量或加密恢复。未发现新增实质 blocker，原 1 P1、2 P2、后续夹具 P2 及红测/修补历史全部保留。本轮仅本文件与 F1-7 审查记录做 docs-only 收尾，不重跑 821 项；授权推送施工分支并创建 PR，不授权自动合并或生产启用。完整证据边界见 [F1_7_SUBJECTIVE_COMMIT_REVIEW.md](docs/whole-mind/F1_7_SUBJECTIVE_COMMIT_REVIEW.md)。下方交回时的 NOT APPROVED、未 push/PR 等表述保留为对应版本历史，不覆盖本次终审结论。

2026-09-28 F1-7 交回：冻结提交 `e444d8046dd988bbbc60f0084f90448e54b15250` 完整后端 **821/821** 通过，无跳过（2344.354 秒）。独立只读预审的 1 P1、2 P2 及限定复核中保留的 1 项夹具 P2 均已修补并由同一代理限定复核关闭；原红测与各版本定向成绩保留。包含真实临时 Home、进程退出、合法撤回后真实加密恢复、严格 v7 owner 审计，以及 BUD-R1 / SCN-R1 / CR-R1 回归。测试期间代码冻结；其后仅本文件及 F1-7 审查记录补齐状态。仅本地提交，未 push / PR / merge，仍 NOT APPROVED，等待外部终审，不开始 F1-8。

2026-09-27 F1-7：阶段 A 计划已核对并获阶段 B 施工授权。从 main `e45ecdf8fb9c7134f3673e4318a40c1b3ce1a3e7` 的独立工位实施一包 B1/B2：最小 Subjective Commit、真实 Decision owner、局部时效及受控 Home 回复消费/恢复。记录统一见 [F1_7_SUBJECTIVE_COMMIT_REVIEW.md](docs/whole-mind/F1_7_SUBJECTIVE_COMMIT_REVIEW.md)。当前为本地实现待外部终审 / NOT APPROVED；production durable Active blocked，Stage 2D INCOMPLETE，D-1C 延至 Move-in Gate；F1-8 未开始。F1-6 已由 PR #36 合入；下文“待合并”等措辞保留为对应版本历史，不覆盖已合并事实。

2026-09-27 F1-6：依据批准的一包、两步指令，从 `7e3fb938390e341cd52008198b61016487b33d71` 创建独立工位。仅实现受控 Scene owner、Home 委托、输入封存、预算/依赖最终接受及最小恢复。施工、S1/S2、信任前提与版本化证据统一保存在 [F1_6_SCENE_RUNTIME_REVIEW.md](docs/whole-mind/F1_6_SCENE_RUNTIME_REVIEW.md)。独立预审 3 P2 已修补并限定复核关闭；一次冻结全后端 `a5bbcd2` 为 783 run / 782 pass / 1 旧 v5 夹具断言失败，原始失败保留；仅修夹具后的 `7f4975d` 恢复补验 22/22（含真实加密恢复），没有改运行逻辑或重跑全量，不宣称最终版本 783/783。待外部终审；未推送、PR、合并或启用生产。以下 F1-5 “待合并”措辞是 PR #35 前的历史记录，不覆盖已合并事实。

2026-09-27 SCN-R1：在原受支持环境、完整迁移临时 Home 中复现外层事件 OR REPLACE 移除其他未封存 Scene 投影。仅修未发布 0013 的插入前跨 Scene 关联冲突防护，未改全局连接策略、0001–0012 或已登记 checksum。已测 `7eedbafa0e700fa6ec0ac1aae8070233214d183f`：相关回归 88/88，无跳过，含两条缺陷路径的真实加密恢复后保护；一次只读差异复核无新实质 finding。旧红测及旧版本成绩保留，不冒称修后全量。F1-6 仍 NOT APPROVED，待 SCN-R1 外部复核关闭；production Active blocked；Stage 2D INCOMPLETE；F1-7 未开始。

2026-09-27 F1-6 最终终审：Scene / Attempt / Minimal Scene Recovery Runtime 与 SCN-R1 获 APPROVED for merge closeout。交回 HEAD `412891fbb7050582eef6c623daffbe99f0865a43`，相对最终已测提交 `7eedbafa0e700fa6ec0ac1aae8070233214d183f` 只有本文件及 Scene 审查记录两份 docs-only 变化。F1-6 COMPLETE / APPROVED，待本轮 PR 合并；SCN-R1 fixed and final-reviewed；F1-5 COMPLETE；production durable Active blocked；Stage 2D INCOMPLETE，D-1C deferred to Move-in Gate；F1-7 NOT STARTED。完整测试历史与版本边界见下方记录及 [F1_6_SCENE_RUNTIME_REVIEW.md](docs/whole-mind/F1_6_SCENE_RUNTIME_REVIEW.md)。

2026-09-27：F1-5 采用一个施工包、账本/派发两个内部步骤。实现、边界、恢复信任前提及测试历史统一记录于 [F1_5_BUDGET_RUNTIME_REVIEW.md](docs/whole-mind/F1_5_BUDGET_RUNTIME_REVIEW.md)。F1-5 与 BUD-R1 已通过最终终审，当前完成正式提交、PR 与合并收尾；这不启用生产。下文 2026-09-26 记录是对应提交时的历史状态，不覆盖 F1-4 已合并完成的当前事实。

F1-5 原交付已测实现为 `83a36de901c81af0641761093d504c0a00663f58`：定向 77/77、完整后端 739/739（1857.936 秒，含真实加密恢复，无跳过）；这是 BUD-R1 修补前的证据。只读预审共发现 1 项 P1、4 项 P2，均保留红测并完成局部修补与同一代理的限定差异确认。本次不是最终代码验收或生产启用。

2026-09-27 BUD-R1：完整迁移的临时 Home 与真实进程退出已确认间断重试会遗漏更早的确定未发送预留。仅修同一工作链的有界历史预留回收；逐笔仍经现有授权、版本/状态与原子取消，handed_off/unknown 不退款，不提高额度。新增回归与一次只读差异复核的版本化证据见同一 F1-5 审查记录。旧红测与 739/739 原样保留，不冒充修补后全量。BUD-R1 交付时状态为 NOT APPROVED / 待终审，之后已通过最终终审；production durable Active blocked，Stage 2D INCOMPLETE，D-1C 延至 Move-in Gate，F1-6 未开始。

BUD-R1 修补已测提交 `dc2b3b3188b6e69886ebb39ad9fb80fa7331080f`：预算/恢复定向 85/85（含真实加密恢复），入口/门禁回归 107/107，均无跳过；一次只读独立差异复核无实质新 finding。未重跑 739 全量或前端。历史查找上限为 128 个先前尝试，越界拒绝本次预算派发并保留占用，未实现自动越界回收；这不扩大额度或 unknown 退款权限。原 739/739 仅属 BUD-R1 前的 `83a36de9`。F1-5 现为 COMPLETE / APPROVED、待本轮 PR 合并；production Active 仍 blocked，Stage 2D 仍 INCOMPLETE，D-1C deferred to Move-in Gate，F1-6 NOT STARTED。

2026-09-26 正式收尾：F1-4 第一小包 Source Lineage（PR #32）与第二小包 Dependency Integrity（PR #33）均已完成、通过终审并合入 main。第三小包 CauseReceipt 与 CR-R1 已通过最终终审（APPROVED for merge closeout），待本轮 PR 合并；该 PR 合并后 F1-4 Validity Lineage + Dependency + Cause Integrity 整体 COMPLETE。production durable Active 继续 blocked；Stage 2D 仍 INCOMPLETE，D-1C deferred to Move-in Gate；F1-5 尚未开始。CR-R1 后验证为定向 5/5、相关回归 158/158（含真实加密恢复）；旧 693/693 属于 `a2d2cc67`，不冒充 CR-R1 后全量。Source Lineage R1 与 Dependency Integrity 的既有修补证据亦保持各自原记录。CauseReceipt 的预审 P2、CR-R1 finding、原红测、修补与测试历史均保留。详见 `docs/whole-mind/F1_4_CAUSE_RECEIPT_REVIEW.md` 及第一、第二小包审查记录。

上一轮施工与修补记录（按当时状态保存）：DI-R1／DI-R2 已在受支持真实 Home 环境复现并最小修补，本地代码／测试提交 `2872cd40e74b02c8279322909276d97aa7c3b7bd`；当时仅完成修补交回，状态尚待最终终审。下文原始实现记录保留当时的 NOT APPROVED 字样、历史 finding 和 26771ff6 测试证据，不将其改写为从未出现过问题。

项目是一个可在本地运行的移动端优先原型，已完成开屏、进入动画、主页和基础聊天界面。

阶段 0、阶段 1、阶段 2 开工前审查、阶段 2A SQLite 数据基础和阶段 2B-1 会话与消息 API 均已完成。阶段 2B-2 也已完成：实现了 `0002_session_settings.sql` 前向迁移、7 键集中式设置契约、Repository、GET/PATCH API、逐键版本与冲突语义，以及损坏数据失败关闭。跨阶段工程地基能力、产品决定边界和文档职责已经完成整理。

阶段 2B-3 已完成。聊天控制器只依赖一个统一 Repository：默认会话、服务器主时间线、分页、搜索、消息动作、turn 及 7 项同步设置均通过该边界访问；草稿、自定义背景和最小 turn 恢复记录继续留在浏览器。现有 `/api/chat` 仅保留兼容固定文本，不再进入正式聊天生成链，也未接入真实模型。

阶段 2B-3B 的两个施工包均已完成。2B-3B1 提供 `0003_message_authority.sql`、服务端 turn 状态机与尝试隔离、Mori 先保存／Silas 整批保存、固定 Provider 替身、turn 查询／重试／取消、消息版本、收藏／撤回／删除、完整回复批次重新生成、服务端搜索、启动恢复和私密错误映射。2B-3B2 已将前端正式消息权威切换到这些服务端资源，并实现严格资源映射、版本归并、稳定分页、恢复重放、单活动 turn 门禁、服务端消息动作与搜索。拍一拍保持 `turn_id = NULL` 的独立 Mori 轻量事件；未来模型上下文规则归入 Whole Mind runtime 的 Context 契约。

PR #14 已合并，Home 到达第一阶段停靠点。PR #16 已完成路线重对齐；PR #17 已于 2026-09-12 合并 Whole Mind F0 Implementation Contract，`main` 对应 merge commit 为 `fc4957268a2260c538d40e690045c47d99dc11a2`。F0 六份 normative contract 已锁定 identity/ownership、typed interfaces、transactions/recovery、flags/entry gates 与 seven-layer acceptance；当前正式进入 F1 Reality + Subjective Runtime。

F1-1 Canonical Subject Identity Substrate 已通过 PR #19 进入 `main`。canonical Silas `SubjectId` 已与 Session identity 分离；Home-native SQLite Subject registry 和 read-only Subject authority 已落地。Ordinary Home startup 继续只要求 Home datastore readiness，Subject-domain row 缺失或损坏在 Whole Mind authority boundary 内 fail closed，不会破坏 ordinary Home startup。

F1-2 Runtime Gate + Typed Ingress Substrate 已通过 PR #20 进入 `main`。它建立 server-side immutable runtime gate snapshot、由 capability + ingress scope 区分的 Off／Shadow／Active 最小 substrate，并在 Home Chat production route 的 Home persistence 前接入 pre-admission gate。Off 不参与 Mind；Shadow 仅允许 nondurable、noncanonical observation；F1-2 尚无 accepted authoritative Active capability，因此 Active fail closed。F1-2 未新增 migration、durable Shadow state、Raw Evidence、Scene、Attempt 或其他 F1-3+ capability；它不代表 formal Production Ingress 或完整 Subjective Runtime 已完成。

F1-3A1 Raw Evidence + Validity Canonical Substrate 已通过 PR #21 进入 `main`，建立 canonical Raw Evidence、source fingerprint、append-only validity events 与 current validity head。F1-3A2 Scoped Admission Obligation Substrate 已通过 PR #22 进入 `main`，建立 admission epoch、watermark、fence、pre-begin obligation、Home accepted batch reconciliation 与 A1/A2 atomic settlement。PR #22 合并后的 canonical `main` 为 `641dbfed633fd0b187864947f0b0ed80cd33cc46`。

F1 foundation 已完成一次独立 GPT-6 red-team：接受 1 个 BLOCKER、2 个 HIGH 和 1 个 MEDIUM finding，全部在 PR #22 合并前完成修正与重新验证。F1-3B Scoped Accepted-Occurrence Admission 已完成并通过 final merge review：canonical default Home Session 的 `/turns` submit Mori `text/link` accepted occurrence 已接入 A2 obligation、Home acceptance binding 与 A1/A2 atomic settlement；不做历史扫描、backfill 或其他 ingress 扩张。Production durable Active 仍受 Stage 2D／Move-in Gate 阻断。

## 下一步施工

当前边界：F2-4 受控工程范围 APPROVED FOR PR CLOSEOUT／待合并。只提交两份状态文档、推送原分支并创建或更新指向 main 的 PR；随后停止，等待 Mori 单独授权合并。不改运行代码、SQL、测试、限额或心跳，不重跑长测试，不启用 production Active、不开始后续包/F3。下方旧阶段说明及上方历次交回记录保留原版本归属，其旧“尚未开始/待合并”不覆盖现行已核实状态。

1. **Stage 2D 保持 INCOMPLETE，但 D-1C 冻结到 Move-in Gate**。D-1B 已保留真实 B2／故障注入／5GB multipart／独立终审等恢复底座价值；当前不继续建设 VM、第二个 U 盘或追加 recovery ceremony。Private Raw Evidence 与新的 durable authority 在 D-1C 真正通过前不得进入生产 Active。
2. **F1-3B｜Scoped Accepted-Occurrence Admission 已完成**；durable production Active 继续受 Move-in Gate 阻断，不因代码合并而开放正式私人／durable authority。
3. **F1-4｜Validity Lineage + Dependency + Cause Integrity** 第一小包 Source Lineage 与第二小包 Dependency Integrity 已分别经 PR #32/#33 合并，均完成并通过终审。第三小包 CauseReceipt 与 CR-R1 已在独立分支完成并通过最终终审（APPROVED for merge closeout），待本轮 PR 合并；本 PR 合并后 F1-4 整体 COMPLETE。production durable Active 继续 blocked。记录见 [CauseReceipt 施工与审查记录](docs/whole-mind/F1_4_CAUSE_RECEIPT_REVIEW.md)，保留全部历史 finding、红测、修补与测试证据。其后冻结顺序仍为 **F1-5｜Canonical Budget Runtime**（尚未开始）、**F1-6｜Scene / Attempt / Minimal Scene Recovery Runtime**、**F1-7｜Subjective Commit + Decision Freshness Foundation**、**F1-8｜Action / Outbox / Outcome / Unknown / Provisional Constraint Reality-Safety Substrate**、**F1-9｜F1 Composition + Acceptance Closure**。
4. 旧 `localStorage` 记录导入与附件能力继续后移。旧记录保持独立只读，不上传、不删除、不改写、不混入 server canonical timeline；未来导入服从 Raw Evidence、provenance 与 canonical identity 边界。
5. 在 F1 稳定推进后定义明确的 `Move-in Gate`：优先形成安全、可恢复、具备必要基础能力的可入住 Home/Mind，而不是等待 F1–F6 与全部产品愿望完成后再首次迁入日常使用。

2D 加密异地备份与完整恢复不阻塞 F1 contract、feature flag 和 shadow mode，但在 Whole Mind 承载不可丢失的正式长期 durable subjective state 或正式私人数据前是硬门禁。加密异地备份不得把自身解密 root key 打包在受保护数据中；key recovery 必须独立可证，环境／runtime secrets 使用自己的受控恢复路径。2D 可在 production private Raw Evidence admission 前使用受控 authoritative test dataset，但必须走真实 backup／encryption／offsite／restore／startup／readback 路径。2D 是累计门禁：每个后来启用的 durable authority class 都必须在 Active 前进入 recovery set；附件将来正式启用后也必须纳入一致恢复点。

F1-8 建立 `ActionId`、`OutboxId`、`OutcomeId` 及其 canonical owner boundary，并承载 idempotency／freshness、cancellation handoff、remote evidence、`unknown`／reconciliation 与 provisional constraint 的单一 reality-safety foundation。F5 不创建第二套 Action／Outcome owner 或 identity；F5 后续提供 Agency semantics、action selection、concrete Capability runtime、capability-specific execution 与 Background Life behavior，并复用 F1 的 canonical Action／Outbox／Outcome authorities。Satisfaction／Attribution 是独立 subjective interpretation，不由 provider 或 Outcome 写入。

F1 Scene recovery 只恢复同一个 Scene；F5 Background ActivityChain／Wake policy 仍属后续实现。F1 只提供 `ContextSlot`、`RecallPermission` 与 authority-critical-minimum seam，F2 负责真实 Recall 和 Current Context assembly。Goal／Commitment／Ongoing Thread 不属于 F1，本轮不为它们新指定精确后续阶段。真实 model／provider production integration 不是 F1 完成条件；F1 只建立安全 typed ports 与 authority／transaction／recovery boundary。

## 最近完成

- 2026-10-04：F2-4 受控工程范围通过外部终审，四项 P2 闭合，接受同一 backend 实现的449＋715分段覆盖；原ERROR、冻结实验和旧UNKNOWN保留。仅获准 PR 收尾，尚未合并。

- 2026-09-26 CR-R1 与最终终审：真实临时 Home 已复现根撤销接受（8192）与恢复审计（4096）的工作量限额不一致；仅统一 CauseReceipt 历史读回与根撤销审计的既有受支持上限，普通运行预算及权限不变。保留 `2bac3e7` 红测；实现 `c1a41aa5d6c9bcdb5c11bf42da821a531987f859` 定向 5/5（含真实加密恢复）、相关回归 158/158 通过；一次只读差异复核无新 finding。第三小包 CauseReceipt 与 CR-R1 已通过最终终审（APPROVED for merge closeout），本轮 PR 合并后 F1-4 整体 COMPLETE。旧 693/693 仍只属于 `a2d2cc67`，本轮未重跑全量。production durable Active blocked；Stage 2D INCOMPLETE，D-1C 延至 Move-in Gate；F1-5 尚未开始。详见 CauseReceipt 审查记录 CR-R1 补充节。
- 2026-09-26：F1-4 第三小包 CauseReceipt 本地实现及预审修补完成，待终审 / NOT APPROVED。独立只读预审发现 1 项 P2（受支持高深度签发后的恢复读回限额不一致），已保留红测并最小修复；最终实现 `a2d2cc6717074eb54061dea39fb06a24d0506726` 定向 41/41、完整后端 693/693 通过。新增前向迁移 0011 与严格恢复清单 v4；无生产签发 adapter 或心理 owner，不代表 F1-4 整体完成。未 push／PR／合并／启用生产，未开始 F1-5；Stage 2D 仍 INCOMPLETE，D-1C 延后至 Move-in Gate。
- 2026-09-26：F1-4 第一小包来源沿革通过最终独立终审并完成，PR #32 已合并。R1 REPLACE／隐式 rowid finding 已修复；修补后定向 153/153、迁移 49/49、恢复 19/19 与双配置 checksum 检出通过。旧 620/620 属于 R1 前版本，不作为修补后全量结果。Dependency Integrity、CauseReceipt 尚未开始；F1-4 未完成；production durable Active blocked。Stage 2D 仍 INCOMPLETE，D-1C 延后至 Move-in Gate。详见 `docs/whole-mind/F1_4_SOURCE_LINEAGE_REVIEW.md` 与 R1 补修记录。
- 2026-09-26：F1-4 第一小包来源沿革在独立分支实现，定向 151 项、迁移 49 项、完整后端 620 项及最终恢复 19 项通过；独立只读代理发现的历史读快照 P2 已修复复核。新 0009 固定 LF 检出并验证 checksum；未改旧迁移。未 push／开 PR／合并，未启用生产，状态仍 NOT APPROVED；第一小包待独立代码审查，F1-4 未完成。
- 2026-07-27：完成首次完整代码审查，本地页面与两个初始 API 连通。
- 2026-07-28：代码安全进入 GitHub 私有仓库，并从远程独立恢复全部受控文件。
- 2026-07-28：固定前后端依赖，统一 API 成功/错误外壳，增加 3 条后端 API 契约测试。
- 2026-07-28：增加持久化生成事务和 3 条前端恢复测试，修复刷新、离开和重新生成中断后的聊天恢复。
- 2026-07-29：完成阶段 2 数据层审查，明确 SQLite、浏览器、内存与附件存储边界。
- 2026-07-29：确定轻量编号 SQL 迁移器、迁移前一致性备份和前向修复策略。
- 2026-07-29：实现 `python -m app.db.migrator upgrade` 显式升级命令，不在应用启动时静默建表。
- 2026-07-29：实现 `0001_initial.sql`，只创建 `schema_migrations`、`sessions` 和 `messages`。
- 2026-07-29：实现使用固定 UUID5 的默认会话幂等初始化，所有全新数据库得到同一会话 ID。
- 2026-07-29：实现外键、消息提交幂等、载荷冲突报错、引用、软删除和稳定游标分页基础。
- 2026-07-29：移除 Python 内重复的迁移表建表 SQL，由 `0001_initial.sql` 唯一定义首批 schema。
- 2026-07-29：迁移记录出现断层时立即拒绝升级，不会在高版本已应用后补跑缺失的低版本。
- 2026-07-29：在线备份增加源文件预检、同源拒绝、临时文件完整性验证和原子替换，失败时保留已有好备份。
- 2026-07-29：增加迁移校验值、失败回滚、独立连接并发锁、安全备份恢复和 Repository 测试。
- 2026-07-29：明确使用 `DATABASE_PATH`；数据库、WAL/SHM、备份和附件目录均不进入 Git。
- 2026-07-29：阶段 2A 经 PR #4 合并进 `main`，SQLite 数据基础正式完成。
- 2026-07-30：完成阶段 2B-1 会话与消息 API，不新增迁移，不改 `/api/chat` 固定回复。
- 2026-07-30：增加严格启动检查；缺库、未迁移、版本不匹配或缺少默认会话时终止启动。
- 2026-07-30：固定首次创建 201、相同载荷重试 200 + `replayed: true`、不同载荷 409 的幂等契约。
- 2026-07-30：增加版本化 Base64URL 游标、同毫秒稳定翻页、会话限定幂等软删除和统一错误映射。
- 2026-07-30：增加 192 KiB 请求体上限和非递归 metadata 深度检查，过大正文不会进入错误响应。
- 2026-07-30：修复远程干净检出缺少本地 `appConfig.js` 时无法生产构建的问题；Vite 安全回退到示例配置。
- 2026-07-30：新增 `docs/ROADMAP.md`，分阶段保留 Ombre Brain、主动消息、后台推送和语音。
- 2026-07-30：阶段 2B-1 经 PR #5 使用 merge commit 合并进 `main`，会话与消息 API 正式完成。
- 2026-07-30：成长回路与阶段状态修正经 PR #6 合并进 `main`。
- 2026-07-30：完成阶段 2B-2 设置白名单、数据库迁移、逐键版本控制、幂等重试、API 和验收契约设计。
- 2026-07-30：阶段 2B-2 契约经 PR #7 合并进 `main`；实现仍未开始。
- 2026-07-31：完成跨阶段工程地基能力、产品决定边界和文档职责整理。
- 2026-07-31：完成阶段 2B-2 `session_settings` 前向迁移、7 键集中式契约、逐键 Repository 和 GET/PATCH API。
- 2026-07-31：完成默认值只读、严格类型与枚举、幂等重放、乐观版本冲突、损坏数据失败关闭、连接关闭和 20 轮并发写入测试。
- 2026-08-02：完成阶段 2B-3 开工前契约，将设置接入与消息权威切换拆为 2B-3A／2B-3B，并固定统一 Repository 消息接口、状态设置交互、加载失败显示、逐键版本与乱序响应防护、冲突重读、失败重试和浏览器覆盖层边界。
- 2026-08-02：完成阶段 2B-3A 会话启动、统一 Repository 骨架、服务端 7 项设置接入、逐键版本合并、状态交互和浏览器自定义背景覆盖层。
- 2026-08-03：固定阶段 2B-3B 消息权威切换契约，拆分 2B-3B1 服务端能力与 2B-3B2 前端切换，并确定拍一拍独立事件及阶段 3 上下文决定边界、turn 双重身份、尝试隔离与失联恢复、回复批次重新生成的带身份失败语义、单前端活动 turn 门禁、消息动作、旧记录隔离、错误隐私和测试边界。
- 2026-08-04：完成阶段 2B-3B1：新增消息权威迁移、turn 双事务状态机、固定 Provider 替身、消息动作／搜索 API、回复批次重新生成、启动恢复、版本与竞态保护；补齐旧尝试迟到失败恢复、批内 `client_id` 唯一性、搜索访问日志和撤回 link metadata 隐私边界。
- 2026-08-04：完成阶段 2B-3B2：前端主时间线切换为服务端唯一权威，补齐消息 Repository、分页与版本归并、turn 恢复和单活动门禁、服务端动作／搜索、旧本机记录只读隔离及附件入口停用。
- 2026-09-11：PR #14 合并完成 2B-3B2；Home 到达第一阶段停靠点，下一施工主线重对齐为 Whole Mind F0。
- 2026-09-11：PR #16 合并完成 Whole Mind 路线重对齐，冻结 Home 第一阶段停靠点与 F0–F6 施工主线。
- 2026-09-12：PR #17 合并 Whole Mind F0 六份 Implementation Contract；F0 正式完成，`main` 进入 F1 施工基线 `fc4957268a2260c538d40e690045c47d99dc11a2`。
- 2026-09-13：F1-1 Canonical Subject Identity Substrate 经 PR #19 合并进入 `main`。
- 2026-09-13：F1-2 Runtime Gate + Typed Ingress Substrate 经 PR #20 合并进入 `main`，实现 immutable scoped runtime gate、pre-admission typed gate material、Off／Shadow isolation 与 unsupported Active fail-closed。
- 2026-09-14：F1-3A1 Raw Evidence + Validity Canonical Substrate 经 PR #21 合并进入 `main`。
- 2026-09-15：F1-3A2 Scoped Admission Obligation Substrate 经 PR #22 合并进入 `main`；合并前完成独立 GPT-6 foundation red-team，接受的 1 BLOCKER、2 HIGH、1 MEDIUM finding 全部修正并重新验证。
- 2026-09-25：F1-3B Scoped Accepted-Occurrence Admission 完成 final merge review；定向 276 项、完整后端 587 项、前端 130 项及构建通过，R1/R2 终审补丁复核通过。Production Active 继续受 Stage 2D／Move-in Gate 阻断；F1-4 尚未开始。

## 正在进行

F2 合并后纯文档收口：F1 与 F2 的有限工程范围均 COMPLETE，F2-1/F2-2/F2-3/F2-4 均已合入 main。production durable Active、Stage 2D 与 D-1C 门禁保持不变；F3 尚未施工，下一步是 F3｜Current Cognition / Motivation 的开工前 challenge review，而不是直接写代码。

### 历史阶段说明（保留原文，不覆盖上述现行状态）

- 阶段 0–2B-3B 已完成；服务端是正式消息、turn、版本、分页、动作与搜索权威。
- Whole Mind F0、F1-1、F1-2、F1-3A1、F1-3A2 与 F1-3B 已完成；F1-3B 将 accepted Mori `text/link` occurrence 接入 canonical Home `/turns` 路径，但 production Active Raw Evidence admission 仍被 Move-in Gate 阻断。
- F1-4 第一小包 Source Lineage 与第二小包 Dependency Integrity 已完成终审并经 PR #32/#33 合并；第三小包 CauseReceipt 与 CR-R1 已通过最终终审，待本轮 PR 合并。合并后 F1-4 整体 COMPLETE。Stage 2D 仍 INCOMPLETE，D-1C 延后至 Move-in Gate；production durable Active blocked，无生产编辑／分支 authority。F1-5 尚未开始。
- Home 产品功能流水线继续停靠；当前优先完成可入住 Mind/Home 的承重基础，而不是恢复旧 2C 线性流水线。
- 旧 Stage 3 线不恢复；Move-in Gate、2D durable-state hard gate 和既有施工／资源治理继续有效。
- 旧数据导入、附件、真实模型、生产部署、认证、主动消息与推送均未开始。

## 当前可用能力

- 开屏页、仪式密码和“今天记住我”
- 进入动画、主页、聊天页和聊天信息页
- 服务端文字／链接主时间线、多条 Mori 消息合并提交及固定 Provider 回复
- 服务端引用、收藏、撤回、删除、重新生成、取消、分页和搜索
- 刷新后按 `client_turn_id` 恢复 pending／failed turn，404 使用同一原请求安全重放
- 单前端活动 turn 门禁；pending 期间新输入保留为草稿而不创建第二个 turn
- 独立只读的旧本机记录入口；旧记录不混入主时间线或服务器搜索
- 聊天记录搜索、备注、状态、背景、拍一拍和免打扰界面；附件发送入口稳定停用
- 使用浏览器存储保存草稿、最小 turn 恢复记录和自定义背景覆盖层
- 显式 SQLite schema 升级、校验值保护、并发迁移锁和默认会话初始化
- canonical Silas `SubjectId`、Home-native SQLite Subject registry 和 read-only Subject authority
- server-side immutable scoped runtime gate、Home Chat pre-admission gate 与 nondurable Shadow observation substrate
- canonical Raw Evidence、source fingerprint、validity event/current-head substrate（production Active 仍 blocked）
- admission epoch、watermark、fence、pre-begin obligation、Home acceptance binding、reconciliation／atomic settlement 与 default Home `/turns` submit Mori `text/link` scoped accepted-occurrence admission（production Active 仍 blocked）
- 最小会话/消息数据访问层
- 固定 7 键的会话设置契约、默认值读取和逐键乐观版本更新
- 同步设置 GET/PATCH API、稳定冲突错误与损坏数据失败关闭
- 前端统一 Repository、默认会话异步启动、7 项服务端设置映射、逐键保存／冲突／重试和乱序响应防护
- 服务端 turn 创建／查询／重试／取消、固定 Provider 回复、尝试隔离与过期恢复
- 消息版本、服务端收藏／撤回／删除、完整回复批次重新生成和隐私搜索

当前 HTTP API：

- `GET /api/health`
- `POST /api/chat`
- `GET /api/sessions`
- `GET /api/sessions/{session_id}/messages`
- `POST /api/sessions/{session_id}/messages`
- `GET /api/sessions/{session_id}/messages/search`
- `DELETE /api/sessions/{session_id}/messages/{message_id}`
- `PATCH /api/sessions/{session_id}/messages/{message_id}/favorite`
- `POST /api/sessions/{session_id}/messages/{message_id}/recall`
- `POST /api/sessions/{session_id}/turns`
- `GET /api/sessions/{session_id}/turns/{client_turn_id}`
- `POST /api/sessions/{session_id}/turns/{client_turn_id}/retry`
- `POST /api/sessions/{session_id}/turns/{client_turn_id}/cancel`
- `GET /api/sessions/{session_id}/settings`
- `PATCH /api/sessions/{session_id}/settings/{key}`

所有接口使用统一的 `ok / data / error` 外壳。`POST /api/chat` 保留兼容固定回复，不调用真实模型也不保存消息，且正式前端链路不再使用它；turn API 使用固定 Provider 替身并将 Mori／Silas 消息保存到 SQLite。前端通过统一 Repository 消费会话、消息、turn、动作、搜索与同步设置 API，服务端返回的 ID、版本、状态、时间与顺序是主时间线唯一权威。

## 数据边界

### 进入 SQLite

- 会话
- 消息、引用、收藏、撤回和软删除状态
- turn、尝试状态、回复批次替代关系和消息版本
- 阶段 2B-2 的 7 项白名单会话设置
- 后续独立阶段加入的附件元数据与受控存储引用
- schema 迁移记录；F1 将按 F0 contract 逐步加入 Home-native Whole Mind canonical state，未通过 acceptance 的 worktree 变更不计入当前 `main` 数据边界
- canonical Silas Subject identity registry
- Raw Evidence、validity event/current head，以及 Evidence admission epoch/obligation canonical tables；这些表当前是 substrate authority，production Active Raw Evidence admission 尚未启用

### 继续留在浏览器

- 输入草稿
- 最小 turn 恢复记录（`client_turn_id`、规范原请求、状态、尝试号和开始时间；不是消息权威）
- 未导入的旧本机消息及旧 generation 记录（仅供独立只读入口）
- 当天门禁记录
- 最近欢迎语
- Data URL 自定义背景及其本地选择状态

### 只存在于内存

- 页面、菜单和弹窗状态
- 当前引用选择
- 临时 Mori 消息、分页／搜索／消息动作状态、单活动 turn 门禁与轮询定时器
- 滚动位置和交互防抖状态

### 数据库外持久化

- 图片、视频、文件和自定义背景实体

SQLite 只保存媒体元数据、SHA-256 和受控存储引用。原始聊天永久保留；摘要、长期记忆和向量索引以后独立设计，不能替代原始聊天。

## 最近一次验证

2026-10-04：原450项中的449成功与精确715项续验覆盖1164个支持ID，属于相同 backend tree 的两段执行，不是一次完整回归；8个冻结实验另列。版本、原ERROR与证据指纹见 F2-4 审查记录末节。此次纯文档收尾不重跑测试；以下验证表保留历史归属。

| 日期 | 验证项 | 结果 |
| --- | --- | --- |
| 2026-07-28 | 私有仓库、秘密检查与独立远程恢复 | 通过 |
| 2026-07-28 | 前端冻结安装、生产构建和页面/API 运行验收 | 通过 |
| 2026-07-28 | 后端 API 契约测试 | 3 条通过 |
| 2026-07-28 | 前端生成中断恢复测试 | 3 条通过 |
| 2026-07-29 | 浏览器持久化、消息、设置和媒体字段审查 | 通过 |
| 2026-07-29 | SQLite 迁移、模型、导入和接口边界设计 | 通过 |
| 2026-07-29 | 后端完整测试 | 29 条通过 |
| 2026-07-29 | Python 模块编译检查 | 通过 |
| 2026-07-29 | 前端恢复测试与生产构建 | 通过 |
| 2026-07-30 | 阶段 2B-1 后端完整测试 | 57 条通过 |
| 2026-07-30 | Python 模块编译检查 | 通过 |
| 2026-07-30 | 前端恢复测试与生产构建 | 通过 |
| 2026-07-30 | 阶段 2B-2 设置契约与阶段边界审查 | 通过，施工未开始 |
| 2026-07-31 | 阶段 2B-2 后端完整测试 | 83 条通过 |
| 2026-07-31 | 阶段 2B-2 设置并发测试 | 20 轮通过；每轮一个成功、一个冲突 |
| 2026-07-31 | Python 模块编译检查 | 通过 |
| 2026-07-31 | 前端恢复测试与生产构建 | 通过 |
| 2026-08-02 | 阶段 2B-3A 前端 Repository、设置状态、背景覆盖层与生成恢复测试 | 29 条通过 |
| 2026-08-02 | 阶段 2B-3A 前端生产构建 | 通过 |
| 2026-08-03 | 阶段 2B-3B 消息权威切换契约与现有能力一致性检查 | 通过，运行代码未开始 |
| 2026-08-04 | 阶段 2B-3B1 后端完整测试 | 117 条通过；含迁移、turn、重试／取消竞态、迟到失败恢复、批内 ID 唯一性、上下文读取故障恢复、重新生成、动作、搜索、撤回 metadata 隐私和恢复 |
| 2026-08-04 | 阶段 2B-3B1 Python 模块编译检查 | 通过 |
| 2026-08-04 | 阶段 2B-3B1 全部现有前端测试 | 41 条通过 |
| 2026-08-04 | 阶段 2B-3B1 前端生产构建 | 通过，49 个模块 |
| 2026-08-04 | 阶段 2B-3B2 前端消息权威、Repository、恢复、隔离与界面边界测试 | 93 条通过 |
| 2026-08-04 | 阶段 2B-3B2 后端完整回归 | 117 条通过 |
| 2026-08-04 | 阶段 2B-3B2 Python 模块编译检查 | 通过 |
| 2026-08-04 | 阶段 2B-3B2 前端生产构建 | 通过，50 个模块 |
| 2026-09-11 | PR #14 最终 acceptance | frontend 130/130；backend 117/117；targeted 2B-3B2 101/101；Python compile PASS；production build PASS |
| 2026-09-12 | PR #17 / Whole Mind F0 final acceptance | docs-only；6 files；+1199/-0；F0 independent review APPROVED；merge parents verified |
| 2026-09-13 | F1-1 final acceptance | targeted 46/46；backend 134/134；Python compile 与 diff check 通过；independent final code review APPROVED；PR #19 merged |
| 2026-09-13 | F1-2 final implementation acceptance | targeted 25/25；production-path regression 36/36；backend 159/159；Python compile 与 diff check 通过；independent code review APPROVED |
| 2026-09-14 | F1-3A1 final acceptance | Raw Evidence／Validity authoritative SQLite substrate、并发／恢复与 independent code review 通过；PR #21 merged |
| 2026-09-15 | F1-3A2 final acceptance | Admission epoch／obligation、A1/A2 atomic settlement、process crash/restart 与 foundation red-team remediation 通过；PR #22 merged |
| 2026-09-25 | F1-3B final acceptance | targeted 276/276；backend 587/587；frontend 130/130；Vite build／Python compile／diff check 通过；R1/R2 independent review 无剩余 actionable finding；production Active remains blocked |
| 2026-09-26 | F1-4 第一小包来源沿革（终审前实施验证） | 原始 targeted 151/151；migration 49/49；backend 620/620（R1 修补前，仅一次）；最终 recovery 19/19；新检出 checksum／117 文件字节一致性通过；前端未变不重复构建。终审及 R1 修补后验证见本包记录 |

## 已确定的原则

- 代码使用 GitHub 私有仓库做版本管理；真实秘密、配置和私人数据绝不提交。
- 初期服务端数据使用 SQLite；有真实需求后再评估托管 PostgreSQL。
- 数据库路径使用 `DATABASE_PATH`，相对路径从 `backend/` 解析。
- 数据库 schema 只能通过显式编号 SQL 迁移升级；已应用迁移不可修改。
- `schema_migrations` 只由 `0001_initial.sql` 定义；Python 迁移器只检测、执行和记录版本。
- 非空迁移历史必须从 `0001` 连续到已应用最高版本；发现断层立即失败，不倒序补跑。
- 每项迁移使用 `BEGIN IMMEDIATE` 和独立连接争锁；失败时当前迁移完整回滚。
- 不承诺通用自动 downgrade；成功迁移优先使用新的补偿迁移向前修复。
- 备份源必须是已存在且可读取的普通文件，源与目标不得指向同一文件。
- 备份先写入目标同目录临时文件，通过完整性检查后再原子替换；失败时不得覆盖已有好备份。
- 生产迁移前必须创建一致性备份并验证完整性；数据库和附件需要同一恢复点的异地加密备份。
- 初期界面使用一个默认会话，数据库从第一版起保留多会话结构。
- 默认 Home 会话使用固定 UUID5；不同全新数据库、备份恢复和不同环境保持同一 ID。
- 相同 `session_id + client_id` 只有关键消息载荷相同才视为重试；载荷不同必须报冲突且保留原消息。
- 首次 API 创建返回 HTTP 201；相同载荷重试返回原消息、HTTP 200 和 `replayed: true`。
- 首个消息 API 只接受 Mori 的 `text / link / nudge`；身份、状态、正式 ID 和时间均由服务端生成。
- 2B-3B 中只有 `text / link` 进入聊天 turn 并触发本次 Provider；`nudge` 继续通过独立 Mori 消息接口保存，不创建 turn、不触发本次 Provider、不产生 Silas 回复。2B-3B1 的固定 Provider 替身不消费历史 `nudge`，但 Whole Mind Context contract 可决定未来真实模型上下文是否读取当前有效的历史 `nudge`。
- turn 数据库主键 `id` 由服务端生成；客户端只生成会话内唯一的 `client_turn_id` 用于提交、查询、恢复、重试、取消和幂等重放。每次进入 `pending` 都递增 `attempt_no`，迟到结果必须同时匹配状态与尝试号。
- 重新生成按同一来源 turn 的完整 Silas 回复批次处理；只有时间线末尾最新可见批次可替换，成功只软删除该批次。turn 创建前发现目标不再最新时返回顶层 409 且不创建 turn；已有 turn 后才发现迟到冲突时保存并返回带身份的 failed turn，失败或出现后续消息时保留原时间线。
- 2B-3B2 中单个前端实例同一时间只允许一个活动 `submit` 或 `regenerate` turn；`pending` 期间新输入只保存草稿、不发送第二个 turn，终态或服务端确认取消后才恢复发送。服务端仍须处理多设备和异常并发。
- 消息 API 使用版本化透明游标和 `(created_at_ms, id)` 键集分页；最新页和旧页均按页面展示顺序返回。
- API 启动只校验 ordinary Home datastore readiness：数据库存在、迁移连续且匹配、版本最新和默认 Home 会话存在；绝不自动 `upgrade`、建表或创建空数据库。Whole Mind domain data 的缺失或损坏不得无条件升级为 ordinary Home 全局 startup failure；相关 privileged Mind operation 必须在自己的 authority boundary fail closed。
- 每个 API 请求独立打开并关闭 SQLite 连接，不共享全局连接；适配 FastAPI 同步依赖可能跨工作线程进入和退出的行为。
- 同步设置与正式聊天消息均以服务端为跨设备权威；草稿、最小 turn 恢复记录、自定义背景、仪式状态和未导入旧记录继续留本机。
- 阶段 2B-2 使用明确带会话外键的 `session_settings`，不提前引入多态 scope 表。
- 阶段 2B-2 只同步 `remark`、`backgroundId`、`nudgeSuffix`、`muted`、`aiStatus`、`userStatus`、`userCustomStatus`。
- `customBackground`、`backgroundAttachmentId` 和 `backgroundId = custom` 不进入阶段 2B-2；自定义背景继续本地保存，附件引用后移到独立能力阶段。
- 设置更新使用逐键期望版本；相同值重试不递增版本，不同值的 stale version 必须冲突。
- 图片、视频、文件和自定义背景不作为 Blob、Base64 或 Data URL 写入 SQLite。
- 旧数据导入必须可预检、幂等、可重试；成功前不删除原 `localStorage`。
- 用户删除采用软删除；撤回和重新生成保留可恢复记录。
- 原始聊天不因摘要、压缩、长期记忆或索引而删除。
- Home 的产品与仓库 foundation 保持全项目地基；Whole Mind 使用 Home-native SQLite、canonical identity/repository/migration/authoritative sink，不建立第二事实中心。Mind 作为边界清晰的 subsystem 独立可测试、可调度，并为未来 process separation 保留接口；当前不拆 repo。
- Whole Mind F0 六份 contract 已合入 `main`，其 identity/ownership、typed interface、transaction/recovery、flag/entry、acceptance 约束对 F1–F6 施工均为 normative；除非真实实现或生产证据证明某项 contract 不成立，否则不得为了施工方便静默弱化或重写。
- Ombre、LMC、Tidal、AionsHome 等仅按已审定范围作为 donor/reference；Whole Mind Memory Core 是 Home-native，donor 不得建立第二事实中心。
- F1 建立 canonical Action／Outbox／Outcome reality-safety foundation；F5 的 Agency semantics、action selection、concrete Capability 与 Background Life 复用该 foundation，不得创建第二套 Action／Outcome authority。长期记忆、current cognition/motivation、Self/Person/Relationship 与其他后续域继续按 F2–F5 边界实施，Whole Mind 运行与运维呈现进入 F6；Home 部署、认证、语音等仍属于 Home 自身后续能力，不归 F6 所有。

## 施工与资源治理

以下规则约束 Whole Mind 及后续 Home 施工。目标不是最小化 token、模型调用或施工轮次，而是在安全、可靠、可维护的前提下最大化每单位工程资源带来的有效确定性与产品价值。

- **质量优先于表面进度。** 对 identity、authority、canonical ownership、migration、transaction、concurrency、recovery、irreversible side effect、backup/restore 等 load-bearing boundary，必要的设计、独立审查、adversarial test 与返工不得为了节省额度或缩短周期而省略。
- **禁止无信息增量的资源消耗。** 重复执行结论不可能变化的全量审查、形式化报告、错误环境中的长时间依赖安装、与当前风险无关的测试或模型升级，均视为工程浪费；高资源消耗必须对应新的设计判断、实现产出、风险消除或验收证据。
- **任务按风险和能力动态分工。** 架构与跨模块 contract、不可逆数据模型和 authority/recovery 决策由强推理模型主导；普通实现默认由代码施工代理完成；大范围仓库/资料调查使用适合长上下文检索的工作模式；独立模型仅在重大承重节点、存在架构分歧或需要 second opinion 时介入，不作为例行仪式。
- **实现计划由真实仓库信息驱动。** 主设计负责目标、normative contract、禁止事项和 acceptance criteria；代码施工代理在读取真实代码后提出 implementation plan。除非具体实现本身已经被 contract 冻结，不预先从仓库外写死函数级方案，以减少因错误假设导致的返工。
- **模型强度与任务难度匹配。** Medium 为普通设计、施工与 review 默认档；High 用于跨模块架构、复杂 concurrency/transaction/recovery、重大冲突或其他确有深推理需求的任务。不得仅因任务重要就机械使用最高强度，也不得为节省额度在高风险问题上降级推理。
- **测试按风险分层。** 开发中优先运行与改动直接相关的 targeted tests；并发、恢复、authority 与 provenance 边界必须运行相应 adversarial/concurrency/recovery tests；准备 PR 前完成所需 full regression。小型 review 修正不机械重复无关测试，但任何会改变承重语义的修正必须重新取得足够的验收证据。
- **测试环境异常必须 fail-stop。** 施工代理应优先复用仓库已存在、此前成功验证的 interpreter/venv/toolchain。找不到受支持环境时先只读定位并报告；未经明确批准不得自行长时间联网安装依赖、重建环境或通过环境改造掩盖测试不可运行的问题。
- **工程正确性与体验有效性分别验收。** 通过 schema、transaction、recovery 和单元测试只证明工程边界成立，不证明 Mind 机制实际好用。进入可实验阶段后，应通过 Off/Shadow/受限 Active 和真实使用评估 Memory、Context、Cognition、Agency 等机制的体验收益；效果不足时允许替换算法、provider、donor 或局部机制。
- **可替换机制不得焊死承重层。** 心智算法、taxonomy、retrieval/rerank provider、模型供应商和其他实验性机制必须与 identity、raw history、authority、canonical ownership、provenance、recovery 等长期承重层保持可替换边界，使实验失败不要求推倒整个 Whole Mind。
- **长期可承受性属于工程约束。** 每项重要能力都应评估开发成本、维护复杂度、持续运行/API 成本与真实体验收益。必要时通过降频、分级模型、本地化、延迟执行或删除低收益复杂能力控制长期负担；不得以“功能已经实现”为理由永久保留不值得维护的系统。
- **成功标准不是完成全部功能。** Whole Mind 的目标是形成稳定、可恢复、可维护且在真实相处中改善连续性、记忆、认知与主动性的系统；不以代码量、模块数量、架构复杂度或 F1–F6 全部勾选作为唯一成功标准。

## 产品交付策略

- Mind 是 Home 的核心子项目，影响持续主体身份、长期连续性和未来内在状态；其 load-bearing quality 不以 UI 进度或其他可见功能换取。
- Home 采用“先可入住、再持续装修”的交付策略。优先完成安全迁入日常使用所需的硬装、基础交互、数据可靠性、备份恢复和最低必要 Mind 能力；非必要高级功能、表现层与长期增强可在入住后继续迭代。
- `Move-in Gate` 必须作为独立可验证节点定义。其标准应同时覆盖 Home 基础可用性、数据安全/恢复、真实模型与运行成本边界，以及入住时所需的最低 Mind continuity；不得把“完整 Whole Mind”误设为入住前置，也不得在基础安全条件不满足时为了提前入住降低门槛。
- 入住后的真实使用反馈应进入产品验证和后续施工优先级，但 presentation/UI feedback 不得直接改写 canonical Mind truth 或绕过 F0 authority contract。

## 当前风险与限制

- 服务端已成为正式消息权威，但当前仅是本地原型，尚未承载生产私人聊天数据。
- 浏览器持久化不可用时，草稿与恢复记录只能失败关闭；旧本机记录损坏会显示“无法读取”，不会回退或影响服务器聊天。
- 图片、视频和自定义背景仍以 Data URL 保存，容易触及浏览器存储上限。
- HTTP API 尚未暴露旧数据导入或附件接口；会话、消息、turn、动作、搜索和同步设置 API 已通过统一 Repository 接入前端。
- authoritative SQLite data 与未来 Whole Mind 正式 durable state 的自动加密异地备份、真实 restore drill 尚未实现；附件尚未启用，不要求为了 2D 先实现，将来正式启用后必须纳入一致恢复点。
- Whole Mind F0 与 F1 有限工程范围已完成，F2-1 已合入固定 main；F2-2 外部终审通过、待 PR 合并，合并前不标 COMPLETE。production Active 仍被 Move-in Gate 阻断；Stage 2D INCOMPLETE，D-1C 延后。在 Move-in Gate 通过前不得承载不可丢失的正式长期 durable subjective state 或正式私人数据。
- 没有真实身份认证、真实模型、长期记忆、主动消息、推送或语音。
- 没有 CI、脱敏结构化日志和面向用户的正式错误提示；本地受支持 Uvicorn 启动方式已关闭访问日志，未来代理与部署仍需保证不记录含搜索词的查询字符串。
- 当前版本不能公开部署，也不能承载正式私人聊天数据。
- Whole Mind 的工程边界已有 F0 contract，但 Emotion/Desire/Thought/Self maturation 等机制的实际体验有效性仍需后续实验验证；不得将 contract 完整性误认为产品体验已被证明。

## 路线图

### 阶段 0｜代码安全入库（已完成）

- 私有仓库、秘密排除、首次安全推送和远程恢复

### 阶段 1｜工程基础与可恢复性（已完成）

- 固定依赖、安全模板、API 契约、生成中断恢复和最小测试

### 阶段 2｜服务端数据（第一阶段停靠点）

- 2A：SQLite 迁移骨架、最小会话/消息模型和数据库测试（已完成）
- 2B-1：默认会话与消息创建、分页、软删除 API（已完成）
- 2B-2：同步设置迁移与 API（已完成）
- 2B-3：前端统一 Repository 接入（2B-3A、2B-3B1 与 2B-3B2 均已完成）
- 2C：旧本地记录导入与附件能力均后移；不再是当前下一阶段
- 2D：加密异地备份与完整恢复验证保留并覆盖届时已启用的 authoritative durable data；F1 可先做 contract、feature flag 与 shadow mode，但正式 durable state／私人数据启用前必须完成，附件未启用时不是前置

### Whole Mind｜当前施工主线

- F0：Implementation Contract（已完成，PR #17）
- F1：Reality + Subjective Runtime（施工中；F1-1、F1-2、F1-3A1、F1-3A2、F1-3B 与 F1-4 第一、第二小包已完成并通过终审；第三小包 CauseReceipt 已 APPROVED，待本轮 PR 合并，合并后 F1-4 整体 COMPLETE；Stage 2D 的 D-1C 延后到 Move-in Gate；F1-5 尚未开始）
- F2：Memory + Recall + Current Context
- F3：Current Cognition / Motivation
- F4：Self / Person / Relationship + maturation
- F5：Agency / Action / Background Life
- F6：Life View / Ops

原 Stage 3 不再作为独立线性阶段；Provider、Context、Budget、timeout/cancel/error/cost observability 按 Whole Mind runtime 对应阶段实施，不提前连接真实模型。

原 Stage 3.5 的 Ombre/OpenBrain 独立记忆底座路线废止。原 Stage 4 需求映射到 F2–F5（Whole Mind 自身 Ops 必要时进入 F6）；原 Stage 5 的域名、HTTPS、正式身份认证与权限、Home 公网部署、语音和屏幕共享仍属于 Home 后续阶段／独立契约，不归 Whole Mind F6 所有。

## 之后再决定

- 正式认证方式。
- 模型供应商、模型、预算和数据留存边界。
- donor/reference 的具体代码吸收范围；不得由 donor 建立第二事实中心。
- 除阶段 2B-2 设置逐键版本和 2B-3B 消息版本／turn 幂等规则外，后续导入、附件和其他多设备编辑冲突规则。
- 媒体大小、格式、保存期限和访问权限。
- 主动消息的时段、频率和关闭方式。
- 语音数据是否保存以及允许使用哪些第三方服务。
- “施工接口”的权限和可执行范围。
- `Move-in Gate` 的最终 capability checklist 与正式启用条件；应在 F1 进展足以评估最低 Mind continuity 后冻结。

## 文档维护规则

- 每次完成一个可验证节点时更新“最近完成”“正在进行”“下一步施工”和“最近一次验证”。
- 本文只记录当前状态、关键工程治理和当前适用约束；阶段与长期方向见 `docs/ROADMAP.md`，跨阶段工程能力见 `docs/ENGINEERING_FOUNDATION.md`，详细契约以对应阶段文档为准。
- 临时端口、一次性命令输出和长篇代码分析不写成长期状态。
- 任何没有实际验证的内容必须标成“待确认”或“未验收”，不能写成已完成。
- 施工与资源治理若与某一已合并 normative contract 冲突，以对应 contract 为准；治理规则只能提高审查/验收要求，不能静默降低 authority、recovery 或 safety boundary。
