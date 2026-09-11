# Mori & Silas｜项目状态

> 最后更新：2026-09-11
> 文档用途：记录当前施工位置、下一步和已确认的关键约束。  
> 阶段 2 数据层设计见 `docs/stage-2-server-data-design.md`。
> 阶段 2B-2 设置契约见 `docs/stage-2b2-sync-settings-contract.md`。
> 阶段 2B-3 前端接入契约见 `docs/stage-2b3-frontend-repository-contract.md`。
> 阶段 2B-3B 消息权威切换契约见 `docs/stage-2b3b-message-authority-contract.md`。
> 跨阶段工程能力与技术边界见 `docs/ENGINEERING_FOUNDATION.md`。
> 长期成长路线见 `docs/ROADMAP.md`；下一施工主线为 Whole Mind F0–F6。

## 现在在哪

项目是一个可在本地运行的移动端优先原型，已完成开屏、进入动画、主页和基础聊天界面。

阶段 0、阶段 1、阶段 2 开工前审查、阶段 2A SQLite 数据基础和阶段 2B-1 会话与消息 API 均已完成。阶段 2B-2 也已完成：实现了 `0002_session_settings.sql` 前向迁移、7 键集中式设置契约、Repository、GET/PATCH API、逐键版本与冲突语义，以及损坏数据失败关闭。跨阶段工程地基能力、产品决定边界和文档职责已经完成整理。

阶段 2B-3 已完成。聊天控制器只依赖一个统一 Repository：默认会话、服务器主时间线、分页、搜索、消息动作、turn 及 7 项同步设置均通过该边界访问；草稿、自定义背景和最小 turn 恢复记录继续留在浏览器。现有 `/api/chat` 仅保留兼容固定文本，不再进入正式聊天生成链，也未接入真实模型。

阶段 2B-3B 的两个施工包均已完成。2B-3B1 提供 `0003_message_authority.sql`、服务端 turn 状态机与尝试隔离、Mori 先保存／Silas 整批保存、固定 Provider 替身、turn 查询／重试／取消、消息版本、收藏／撤回／删除、完整回复批次重新生成、服务端搜索、启动恢复和私密错误映射。2B-3B2 已将前端正式消息权威切换到这些服务端资源，并实现严格资源映射、版本归并、稳定分页、恢复重放、单活动 turn 门禁、服务端消息动作与搜索。拍一拍保持 `turn_id = NULL` 的独立 Mori 轻量事件；未来模型上下文规则归入 Whole Mind runtime 的 Context 契约。

PR #14 已合并，阶段 2B-3B2 正式完成；PR #14 后的 Home 作为第一阶段停靠点。原 Home 产品功能流水线暂停，当前施工主线转为 Whole Mind，下一步是 F0 Implementation Contract。

## 下一步施工

1. 下一步是 Whole Mind F0 Implementation Contract；先固定可实施边界与验收，不在本轮路线重对齐中编写 contract 或实现 Mind。
2. 旧 `localStorage` 记录导入与附件能力均后移。旧记录保持独立只读，不上传、不删除、不改写、不混入 server canonical timeline；未来导入服从 F0/F1 的 Raw Evidence、provenance 与 canonical identity 边界。
3. 第一版 Whole Mind 继续只使用现有 `text / link` canonical interaction。Provider、Context、Budget、timeout/cancel/error/cost observability 归入 Whole Mind runtime 的对应阶段；当前不连接真实模型。

2D 加密异地备份与完整恢复不阻塞 F0/F1 contract、feature flag 和 shadow mode，但在 Whole Mind 承载不可丢失的正式长期 durable subjective state 或正式私人数据前是硬门禁。它覆盖届时已经启用的 authoritative durable data；附件尚未启用时不构成前置，将来正式启用后再纳入一致恢复点。

## 最近完成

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

## 正在进行

- 阶段 0–2B-3B 已完成；PR #14 / 2B-3B2 已合并，服务端是正式消息、turn、版本、分页、动作与搜索权威。
- Home 产品功能流水线停靠；下一步不再是 2C，而是 Whole Mind F0 Implementation Contract。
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
- schema 迁移记录；旧数据导入批次待 F0/F1 确定 Raw Evidence、provenance 与 canonical identity 边界后再设计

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
- 2B-3B 中只有 `text / link` 进入聊天 turn 并触发本次 Provider；`nudge` 继续通过独立 Mori 消息接口保存，不创建 turn、不触发本次 Provider、不产生 Silas 回复。2B-3B1 的固定 Provider 替身不消费历史 `nudge`，但阶段 3 仍可决定真实模型上下文是否读取当前有效的历史 `nudge`。
- turn 数据库主键 `id` 由服务端生成；客户端只生成会话内唯一的 `client_turn_id` 用于提交、查询、恢复、重试、取消和幂等重放。每次进入 `pending` 都递增 `attempt_no`，迟到结果必须同时匹配状态与尝试号。
- 重新生成按同一来源 turn 的完整 Silas 回复批次处理；只有时间线末尾最新可见批次可替换，成功只软删除该批次。turn 创建前发现目标不再最新时返回顶层 409 且不创建 turn；已有 turn 后才发现迟到冲突时保存并返回带身份的 failed turn，失败或出现后续消息时保留原时间线。
- 2B-3B2 中单个前端实例同一时间只允许一个活动 `submit` 或 `regenerate` turn；`pending` 期间新输入只保存草稿、不发送第二个 turn，终态或服务端确认取消后才恢复发送。服务端仍须处理多设备和异常并发。
- 消息 API 使用版本化透明游标和 `(created_at_ms, id)` 键集分页；最新页和旧页均按页面展示顺序返回。
- API 启动只校验数据库存在、迁移连续且匹配、版本最新和默认 Home 会话存在；绝不自动 `upgrade`、建表或创建空数据库。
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
- 首个迁移不创建或引用 `import_batches`；导入字段须等待 Whole Mind F0/F1 的 Raw Evidence、provenance 与 canonical identity 边界，再通过未来新前向迁移加入。
- Home 的产品与仓库 foundation 保持全项目地基；当前已实现 authoritative SQLite data foundation、migration/repository，以及 message/turn 等 canonical authority。未来 Whole Mind 的 Raw Evidence、Scene、Action/Outcome、Memory 等对象必须使用 Home-native canonical identity，不建立第二事实中心。Mind 作为边界清晰的 subsystem 独立可测试、可调度，并为未来 process separation 保留接口；当前不拆 repo、不新增 runtime。
- Ombre、LMC、Tidal 等只作为 donor/reference；Whole Mind Memory Core 是 Home-native，不实施原 Stage 3.5 的 Ombre/OpenBrain 独立记忆底座路线。
- 长期记忆、AI state、主动性、background life 与成长需求映射进 Whole Mind F2–F5，必要的运行与运维呈现进入 F6；语音等高级交互继续保留但不提前施工。

## 当前风险与限制

- 服务端已成为正式消息权威，但当前仅是本地原型，尚未承载生产私人聊天数据。
- 浏览器持久化不可用时，草稿与恢复记录只能失败关闭；旧本机记录损坏会显示“无法读取”，不会回退或影响服务器聊天。
- 图片、视频和自定义背景仍以 Data URL 保存，容易触及浏览器存储上限。
- HTTP API 尚未暴露旧数据导入或附件接口；会话、消息、turn、动作、搜索和同步设置 API 已通过统一 Repository 接入前端。
- SQLite 尚未承载正式私人聊天；阶段 2B-1 只由临时数据库测试验证。
- authoritative SQLite data 与未来 Whole Mind 正式 durable state 的自动加密异地备份、真实 restore drill 尚未实现；附件尚未启用，不要求为了 2D 先实现，将来正式启用后必须纳入一致恢复点。
- Whole Mind F0 contract 与 F1–F6 均尚未施工；2D 完成前不得让 Whole Mind 承载不可丢失的正式长期 durable subjective state 或正式私人数据。
- 没有真实身份认证、真实模型、长期记忆、主动消息、推送或语音。
- 没有 CI、脱敏结构化日志和面向用户的正式错误提示；本地受支持 Uvicorn 启动方式已关闭访问日志，未来代理与部署仍需保证不记录含搜索词的查询字符串。
- 当前版本不能公开部署，也不能承载正式私人聊天数据。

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
- 2D：加密异地备份与完整恢复验证保留并覆盖届时已启用的 authoritative durable data；F0/F1 可先做 contract、feature flag 与 shadow mode，但正式 durable state／私人数据启用前必须完成，附件未启用时不是前置

### Whole Mind｜下一施工主线

- F0：Implementation Contract
- F1：Reality + Subjective Runtime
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

## 文档维护规则

- 每次完成一个可验证节点时更新“最近完成”“正在进行”“下一步施工”和“最近一次验证”。
- 本文只记录当前状态；阶段与长期方向见 `docs/ROADMAP.md`，跨阶段工程能力见 `docs/ENGINEERING_FOUNDATION.md`，详细契约以对应阶段文档为准。
- 临时端口、一次性命令输出和长篇代码分析不写成长期状态。
- 任何没有实际验证的内容必须标成“待确认”，不能写成已完成。
