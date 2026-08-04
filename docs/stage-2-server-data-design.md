# Mori & Silas｜阶段 2 数据层审查

> 审查日期：2026-07-29  
> 审查基线：`main` at `d7422e21d1bca48fbd36e6872744b667f3cdc017`  
> 范围：浏览器持久化、前端数据模型、SQLite 候选模型、旧数据导入、接口边界和后续施工顺序。  
> 本文只做设计审查，不创建数据库、不增加依赖、不接入真实模型，也不修改真实配置。

> 实现更新（2026-08-03）：阶段 2A、2B-1、2B-2 已合并；2B-3B1 已在本地实现并等待验收。当前实际 schema 为 `0001_initial.sql`、`0002_session_settings.sql`、`0003_message_authority.sql`。本次实现没有导入旧记录、没有附件实体、没有真实模型，也没有切换前端消息权威。

## 1. 结论

阶段 1 已具备继续建设的基础，阶段 2 可以开始，但不应把现有 `localStorage` 对象直接整体搬进 SQLite。

首批数据边界确定为：

- SQLite 保存会话、消息、附件元数据和需要跨设备同步的聊天设置。
- 浏览器继续保存输入草稿、生成恢复事务、当天门禁记录和最近欢迎语。
- 页面、菜单、滚动位置和请求控制器等临时状态只存在于运行内存。
- 图片、视频、文件和自定义背景的实体不进入 SQLite；SQLite 只保存元数据、校验值和受控存储引用。
- 原始聊天永久保留。以后增加摘要、长期记忆或向量索引时，它们必须是独立派生数据，不能替代或删除原始聊天。
- 初期产品仍按一个默认会话使用，但数据库从第一版起保留 `sessions`，避免以后为多会话重写全部消息关系。

阶段 2 的第一项实现应是“SQLite 迁移骨架 + 最小会话/消息模型 + 数据库测试”，不是直接迁移浏览器里的真实聊天。

首个迁移 `0001_initial.sql` 只创建 `schema_migrations`、`sessions` 和 `messages`。`messages` 首版不包含 `import_batch_id`、`source_message_id`，也不依赖尚未创建的 `import_batches`。导入批次、来源追踪及其唯一约束统一留到阶段 2C，由新的前向迁移按“先创建 `import_batches`，再扩展 `messages`”的顺序加入。

## 2. 当前持久化清单

代码中没有 Cookie、IndexedDB、Cache Storage 或 Service Worker 持久化。当前持久化全部使用 `localStorage`。

### 2.1 当前 key

| key | 数据结构 | 写入位置 | 读取位置 | 生命周期 | 目标归属 |
| --- | --- | --- | --- | --- | --- |
| `mori-silas-chat-messages-v1` | 消息对象数组 | `chatStorage.saveMessages` | `chatStorage.loadMessages` | 长期；删除站点数据前一直存在 | 迁入 SQLite |
| `mori-silas-chat-settings-v1` | 合并后的聊天设置对象 | `chatStorage.saveChatSettings` | `chatStorage.loadChatSettings` | 长期 | 可同步部分迁入 SQLite |
| `mori-silas-chat-draft-v1` | `{ value, savedAt }` | `chatStorage.saveDraft` | `chatStorage.loadDraft` | 本机草稿 | 留在浏览器 |
| `mori-silas-chat-generation-v1` | 版本化生成恢复事务或 `null` | `chatStorage.saveGeneration` | `chatStorage.loadGeneration` | 一次生成请求；成功或恢复后清除 | 留在浏览器 |
| `mori-silas-door-pass-v5` | `door-pass:v1` 当天通行记录 | `rememberDoorForToday` | `isDoorRememberedToday` | 仅北京时间当天有效 | 留在浏览器 |
| `mori-silas-last-welcome` | `{ message, savedAt }` | `setLastWelcome` | `getLastWelcome` | 长期保存最近一次文案 | 留在浏览器 |

### 2.2 旧 key

应用启动时会清理以下旧门禁 key：

- `mori-silas-door-pass`
- `mori-silas-door-pass-v2`
- `mori-silas-door-pass-v3`
- `mori-silas-door-pass-v4`

这些 key 只包含仪式门禁状态，不属于聊天数据，不进入服务端导入范围。

### 2.3 当前异常行为

`src/utils/storage.js` 对读取、解析、写入和删除错误全部静默处理：

- JSON 损坏会被当作“没有数据”。
- 浏览器禁用存储会被当作写入成功。
- `QuotaExceededError` 会被吞掉。
- 调用方无法区分“成功保存”和“保存失败”。
- `clearGeneration()` 实际写入字符串 `null`，没有删除 key。

这对门禁和欢迎语可以容忍，但对聊天和迁移不安全。后续导入前必须让存储层返回明确结果，并提供不含私人内容的错误状态；不能在控制台打印完整聊天载荷。

## 3. 当前前端数据模型

### 3.1 消息公共字段

当前消息对象可能包含：

| 字段 | 含义 | 服务端处理 |
| --- | --- | --- |
| `id` | 前端生成的消息 ID | 普通提交映射为 `client_id`；阶段 2C 导入时另保留为 `source_message_id`；服务端另发正式 ID |
| `role` | `mori`、`silas` 或 `system` | 保存并校验枚举 |
| `type` | 文本、图片、视频、文件、链接、拍一拍、撤回等 | 保存并校验枚举 |
| `content` | 文本、文件名、系统提示或链接 | 保存 |
| `createdAt` | Unix 毫秒时间戳 | 保存为 `created_at_ms` |
| `status` | `sending`、`sent`、`failed`、`recalled` | 保存用户可见状态；服务端不信任任意值 |
| `replyToId` | 被引用消息 ID | 转换为正式 `reply_to_id` |
| `groupId` | 一组模型回复的临时分组 | 可保存为 `group_id` |
| `pendingModelSubmission` | 当前批次是否等待模型回复 | 不作为服务端消息事实；继续属于请求/恢复流程 |
| `isFavorite` | 收藏状态 | 保存 |
| `originalContent` | 撤回前的原内容 | 保存；撤回不等于删除 |

`date-divider` 已声明为消息类型，但当前日期和时间分隔由页面根据时间动态生成，不应保存成数据库消息。

### 3.2 类型专有字段

| 消息类型 | 额外字段 | 处理 |
| --- | --- | --- |
| `image` / `video` | `fileName`、`fileSize`、`fileType`、`mediaUrl` | 元数据入 SQLite；Data URL 解码后存数据库外 |
| `file` | `fileName`、`fileSize`、`fileType` | 元数据入 SQLite；当前没有保存文件实体 |
| `link` | `linkTitle`、`linkSource` | 保存；展示时仍需安全校验 URL |
| `nudge` | `nudge.from`、`nudge.to`、`nudge.suffix` | 首批可保存在 `metadata_json` |
| `recall` | `originalContent`、`status=recalled` | 保存为撤回状态和原内容，不创建第二份附件 |

当前“文件消息”只保存文件名、大小和 MIME 类型，刷新后并不能重新取得文件内容。导入不能把这类元数据误报为“文件已备份”。

### 3.3 聊天设置

当前设置字段为：

- `remark`
- `backgroundId`
- `customBackground`
- `nudgeSuffix`
- `muted`
- `aiStatus`
- `userStatus`
- `userCustomStatus`

处理决定：

- `remark`、`backgroundId`、`nudgeSuffix`、`muted`、`aiStatus`、`userStatus`、`userCustomStatus` 可同步。
- `customBackground` 目前是 Data URL，不直接写入 SQLite。以后改为附件引用后再同步。
- `aiStatus` 当前是手动设置值；阶段 4 若改为 AI 结构化状态，应迁移到独立状态模型，不继续混在普通设置里。

### 3.4 仅本地或仅内存的数据

以下数据不进入 SQLite：

- 输入草稿 `draft`
- 生成恢复事务 `generation`
- 当天门禁记录 `doorPass`
- 最近欢迎语 `lastWelcome`
- 当前子页面、操作菜单、确认弹窗
- 当前引用选择 `replyToId`
- 生成中的 `AbortController`、定时器和活动请求引用
- 滚动位置、拍一拍防抖时间
- 门禁输入框中的明文暗号

仪式暗号的前端 SHA-256 摘要也不构成正式认证。阶段 2 不把它升级为账号凭据。

## 4. 数据归属

| 数据 | 权威来源 | 是否跨设备 | 备份要求 |
| --- | --- | --- | --- |
| 会话、消息、引用、收藏、撤回 | SQLite | 是 | 加密异地备份 |
| 同步型聊天设置 | SQLite | 是 | 随数据库备份 |
| 附件元数据 | SQLite | 是 | 随数据库备份 |
| 附件实体 | VPS 受控数据目录，后续可替换为对象存储 | 是 | 与数据库同一恢复点备份 |
| 草稿 | 浏览器 | 否 | 不要求 |
| 生成恢复事务 | 浏览器 | 否 | 不要求 |
| 门禁与最近欢迎语 | 浏览器 | 否 | 不要求 |
| 页面与请求状态 | 内存 | 否 | 不要求 |
| 摘要、长期记忆、向量索引 | 后续独立模型 | 待定 | 不能替代原始聊天备份 |

数据库和附件必须作为一个恢复单元。只恢复 SQLite、没有恢复附件目录，不算完整恢复。

## 5. SQLite 最小模型

本节同时记录长期候选模型与分期落地顺序。`0001_initial.sql` 落地 `schema_migrations`、`sessions`、`messages`；`0002_session_settings.sql` 已加入白名单会话设置；`0003_message_authority.sql` 已加入 turn、消息版本和消息到 turn 的关联。`attachments` 与 `import_batches` 仍属于后续迁移候选。

第一版不建立 `users`、`memories`、`summaries`、`embeddings`、`model_runs` 或通知表。正式认证和真实模型仍属于后续阶段。

所有 ID 使用服务端生成的 TEXT UUID。所有时间统一使用 Unix 毫秒并以 `_ms` 结尾。布尔值使用 `INTEGER NOT NULL CHECK (... IN (0, 1))`。连接启动时启用外键。

### 5.1 `schema_migrations`

| 字段 | 约束 |
| --- | --- |
| `version` | INTEGER PRIMARY KEY |
| `name` | TEXT NOT NULL |
| `checksum` | TEXT NOT NULL |
| `applied_at_ms` | INTEGER NOT NULL |

用途：记录已经执行的正式 SQL 迁移。禁止用应用启动时的 `create_all` 代替迁移历史。

### 5.2 `sessions`

| 字段 | 约束 |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `kind` | TEXT NOT NULL，首期为 `home` |
| `title` | TEXT NOT NULL DEFAULT `''` |
| `created_at_ms` | INTEGER NOT NULL |
| `updated_at_ms` | INTEGER NOT NULL |
| `last_message_at_ms` | INTEGER |
| `archived_at_ms` | INTEGER |

首期只创建一个默认会话，但 API 和消息外键始终使用 `session_id`。

### 5.3 `messages`

| 字段 | 约束 |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `session_id` | TEXT NOT NULL REFERENCES `sessions(id)` |
| `client_id` | TEXT，用于普通客户端提交重试；旧数据导入的来源 ID 在阶段 2C 使用 `source_message_id` |
| `role` | TEXT NOT NULL，枚举校验 |
| `type` | TEXT NOT NULL，枚举校验 |
| `content` | TEXT NOT NULL DEFAULT `''` |
| `status` | TEXT NOT NULL |
| `reply_to_id` | TEXT REFERENCES `messages(id)` |
| `group_id` | TEXT |
| `is_favorite` | INTEGER NOT NULL DEFAULT 0 |
| `original_content` | TEXT |
| `metadata_json` | TEXT NOT NULL DEFAULT `'{}'`，仅存类型专有小字段 |
| `created_at_ms` | INTEGER NOT NULL |
| `updated_at_ms` | INTEGER NOT NULL |
| `recalled_at_ms` | INTEGER |
| `deleted_at_ms` | INTEGER |
| `delete_reason` | TEXT |
| `turn_id` | TEXT REFERENCES `turns(id)`；独立 `nudge` 为 NULL |
| `version` | INTEGER NOT NULL DEFAULT 1，实际动作才递增 |

约束与索引：

- `UNIQUE(session_id, client_id)`，`client_id` 非空时保证普通消息重试不生成重复消息。
- `(session_id, created_at_ms, id)`，用于稳定分页。
- `(session_id, deleted_at_ms, created_at_ms)`，用于默认隐藏删除消息。
- `reply_to_id` 索引，用于引用完整性检查。
- 收藏消息建立部分索引：`WHERE is_favorite = 1 AND deleted_at_ms IS NULL`。

删除规则：

- 用户手动删除采用软删除，默认查询不返回。
- 撤回不是删除，保留 `original_content` 和 `recalled_at_ms`。
- 重新生成覆盖的旧回复采用软删除并记录 `delete_reason='regenerated'`。
- 后续单独提供彻底清除流程；备份按保留周期自然淘汰，不能承诺删除后立刻从所有历史备份消失。

阶段 2C 增加旧数据导入时，新迁移必须先创建 `import_batches`，再通过 SQLite 表重建方式向 `messages` 增加 `import_batch_id`、`source_message_id`、对应外键和 `UNIQUE(import_batch_id, source_message_id)`。不能回头修改已经应用的 `0001_initial.sql`。

### 5.3.1 `turns`（阶段 2B-3B1 已实现）

`0003_message_authority.sql` 新增 turn 资源，核心字段为：

| 字段 | 约束或用途 |
| --- | --- |
| `id` | 服务端生成的 TEXT UUID 主键；消息外键只引用它 |
| `session_id` | 会话外键 |
| `client_turn_id` | 客户端幂等身份；`UNIQUE(session_id, client_turn_id)` |
| `kind` | `submit` 或 `regenerate` |
| `request_hash` | 规范语义载荷的稳定摘要，不保存请求正文副本 |
| `status` | `pending / completed / failed / canceled` |
| `attempt_no` | 当前尝试号；完成、失败、取消和恢复均条件校验 |
| `attempt_started_at_ms / attempt_expires_at_ms` | 服务端受控尝试期限，用于失联恢复 |
| `regenerate_from_message_id / expected_message_version` | 重新生成目标批次最后一条消息及期望版本 |
| `replaces_turn_id` | 新回复批次替代的来源 turn |
| `error_code` | 只保存稳定领域错误码，不保存 Provider 或数据库异常 |

turn 首次事务原子保存 `pending` 与 Mori 批次；Provider 在事务外调用；第二个短事务原子保存完整 Silas 批次与终态。重新生成只在成功时软删除最新完整 Silas 批次。第一笔事务前的目标冲突不创建 turn；已有 turn 后发现的迟到冲突保存为带身份的 failed turn。

### 5.4 `attachments`（阶段 2C 候选）

| 字段 | 约束 |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `message_id` | TEXT REFERENCES `messages(id)`；聊天附件必填，背景附件为空 |
| `kind` | TEXT NOT NULL：`image`、`video`、`file`、`background` |
| `original_name` | TEXT NOT NULL DEFAULT `''` |
| `mime_type` | TEXT NOT NULL DEFAULT `application/octet-stream` |
| `size_bytes` | INTEGER NOT NULL |
| `storage_key` | TEXT NOT NULL；受控相对路径或对象键，不能是任意本机路径 |
| `sha256` | TEXT NOT NULL |
| `created_at_ms` | INTEGER NOT NULL |
| `deleted_at_ms` | INTEGER |
| `import_batch_id` | TEXT REFERENCES `import_batches(id)` |
| `source_attachment_id` | TEXT |

索引：

- `message_id`
- `sha256`
- `UNIQUE(import_batch_id, source_attachment_id)`，来源 ID 非空时生效

SQLite 不保存 Blob、Base64 或 Data URL。文件名只用于显示，不能直接拼接服务端路径。

### 5.5 `session_settings`（阶段 2B-2 已实现）

| 字段 | 约束 |
| --- | --- |
| `session_id` | TEXT NOT NULL REFERENCES `sessions(id)` |
| `key` | TEXT NOT NULL |
| `value_json` | TEXT NOT NULL |
| `version` | INTEGER NOT NULL |
| `updated_at_ms` | INTEGER NOT NULL |

主键为 `(session_id, key)`。服务层只接受白名单 key，并逐项校验值；不能把任意 JSON 原样写进数据库。

首批白名单：

- `remark`
- `backgroundId`
- `nudgeSuffix`
- `muted`
- `aiStatus`
- `userStatus`
- `userCustomStatus`

### 5.6 `import_batches`（阶段 2C 候选）

| 字段 | 约束 |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `source` | TEXT NOT NULL，首期为 `local-storage` |
| `source_schema` | TEXT NOT NULL |
| `fingerprint` | TEXT NOT NULL UNIQUE |
| `status` | TEXT NOT NULL：`previewed`、`running`、`completed`、`failed` |
| `session_id` | TEXT REFERENCES `sessions(id)` |
| `message_count` | INTEGER NOT NULL DEFAULT 0 |
| `attachment_count` | INTEGER NOT NULL DEFAULT 0 |
| `warning_count` | INTEGER NOT NULL DEFAULT 0 |
| `error_code` | TEXT |
| `created_at_ms` | INTEGER NOT NULL |
| `completed_at_ms` | INTEGER |

不把完整原始导入文件塞进 SQLite。导入前生成的用户可下载归档和校验值由迁移流程单独管理。

## 6. 迁移规则

### 6.1 迁移工具选型

| 方案 | 优点 | 代价 | 本项目结论 |
| --- | --- | --- | --- |
| Alembic | 生态成熟，适合 SQLAlchemy 模型驱动项目；升级、降级和分支迁移能力完整 | 当前项目没有 SQLAlchemy；为三张 SQLite 表引入 ORM 与额外依赖，学习和维护成本偏高 | 暂不采用；若后续引入 SQLAlchemy 或多数据库，再重新评估 |
| 项目内轻量编号 SQL 运行器 | 依赖少、SQL 明确、适合当前 FastAPI + `sqlite3` + 小规模单实例 | 校验、并发锁、失败恢复和测试必须由项目自己实现 | **唯一推荐**，阶段 2A 采用 |

迁移实现固定为：

- SQL 文件放在 `backend/app/db/migrations/`，按 `0001_initial.sql` 这类不可变编号命名。
- 运行器放在 `backend/app/db/migrator.py`，提供显式命令 `python -m app.db.migrator upgrade`。
- 应用启动不自动建表、不自动改 schema；启动时只检查数据库版本，存在待执行迁移时拒绝进入可写状态并给出明确错误。
- `0001_initial.sql` 只创建 `schema_migrations`、`sessions`、`messages`，不出现 `import_batches` 外键。

### 6.2 初始化、升级与迁移记录

- 初始化空数据库时，运行器先在事务内创建 `schema_migrations`，再按编号顺序执行所有未应用迁移。
- 已有数据库升级时，读取 `schema_migrations` 后只执行更高版本；迁移版本不得跳号、重复或倒序。
- 每个 SQL 文件计算 SHA-256，执行成功后记录 `version`、`name`、`checksum`、`applied_at_ms`。
- 已执行迁移的文件内容或校验值发生变化时立即失败，禁止悄悄覆盖历史。
- 单项迁移使用 `BEGIN IMMEDIATE` 获取写锁并在一个事务中完成；并发迁移只能有一个成功进入。
- 每次连接启用 `PRAGMA foreign_keys = ON`、WAL 和合理的 `busy_timeout`。
- 数据库文件、WAL/SHM、备份和附件目录必须被 Git 忽略。

### 6.3 回滚与生产失败恢复

首版不提供通用自动 `downgrade`。对已经成功应用并承载真实数据的迁移，优先新增补偿迁移继续向前；只有经过单独验证、确认不会丢数据的迁移，才可以附带专用反向脚本。

生产迁移顺序固定为：

1. 暂停写入并确认当前版本健康。
2. 对 SQLite 使用在线备份 API 或等价一致性备份；有附件后，数据库与附件目录必须处于同一恢复点。
3. 对备份执行 `PRAGMA integrity_check`，记录数据库版本和文件校验值，并把加密副本保存到 VPS 之外。
4. 显式运行 `upgrade`，再运行临时数据库测试和最小健康检查。
5. 验证通过后才启动新版本并恢复写入。

若迁移 SQL 失败，当前迁移事务自动回滚，运行器非零退出，新版本不得启动；若失败发生在事务外操作、SQLite 不支持直接撤销的结构变化，或迁移后应用验证失败，则停止写入并恢复迁移前一致性备份。不能把“所有迁移都能安全自动 downgrade”写成承诺。

### 6.4 迁移测试

阶段 2A 至少覆盖：

- 全新临时数据库从零升级到最新版本。
- 已升级数据库重复执行时不产生变化。
- 已应用 SQL 被修改后校验值不匹配并拒绝启动。
- 中途失败时当前迁移整项回滚，迁移记录不前进。
- 两个迁移进程竞争时只有一个持有写锁。
- 外键、消息幂等、引用关系、软删除和稳定分页索引生效。
- 从迁移前备份恢复后能够重新升级并通过一致性检查。

### 6.5 `localStorage` 导入

导入分为四步：

1. **导出**：浏览器生成带 `schemaVersion`、`exportedAt`、原 key 和 SHA-256 的本地归档；此时不写数据库。
2. **预检**：服务端校验结构、枚举、ID、引用、时间、媒体大小和重复项，只返回统计与警告。
3. **提交**：以归档 fingerprint 查找或创建同一 `import_batch`，在事务中逐项 upsert；重复提交同一归档不会生成重复消息。
4. **确认**：只有服务端返回 `completed`，并完成消息数量与附件校验后，界面才可以提供“保留原数据”或“手动清理本地副本”的选择。默认保留。

失败规则：

- 任意校验失败都不删除或改写原 `localStorage`。
- 导入失败的数据库事务回滚；已暂存但未提交的附件清理。
- 含 Data URL 的归档只有在附件存储可用、解码与 SHA-256 校验都成功时才允许完成。
- 只有文件元数据、没有文件实体的旧文件消息必须标成“仅元数据”，不能显示为完整备份。
- 未知字段保留在导出归档中，但不自动进入数据库。
- 损坏 JSON 先导出原始字符串用于人工恢复，不把它当作空聊天覆盖服务器数据。

## 7. 前后端边界

### 7.1 前端 Repository

聊天控制器只依赖统一 Repository，不直接访问 `localStorage` 或 `fetch`：

- `listSessions`
- `listMessages`
- `createMessage`
- `updateMessage`
- `deleteMessage`
- `loadSettings`
- `saveSetting`
- `previewLocalImport`
- `commitLocalImport`

阶段 2 完成后：

- 服务端 Repository 成为会话、消息和同步设置的默认实现。
- 本地 Repository 只负责草稿、生成事务、门禁、欢迎语和迁移源读取。
- 真实模型 Provider 仍是独立层，不能直接读写浏览器存储。

### 7.2 当前服务端 API 与后续候选

继续使用现有 `ok / data / error` 外壳。2B-3B1 本地实现后，当前消息权威相关接口为：

- `GET /api/sessions`
- `GET /api/sessions/{session_id}/messages?cursor=...&limit=...`
- `POST /api/sessions/{session_id}/messages`
- `GET /api/sessions/{session_id}/messages/search?query=...&cursor=...&limit=...`
- `PATCH /api/sessions/{session_id}/messages/{message_id}/favorite`
- `POST /api/sessions/{session_id}/messages/{message_id}/recall`
- `DELETE /api/sessions/{session_id}/messages/{message_id}`
- `POST /api/sessions/{session_id}/turns`
- `GET /api/sessions/{session_id}/turns/{client_turn_id}`
- `POST /api/sessions/{session_id}/turns/{client_turn_id}/retry`
- `POST /api/sessions/{session_id}/turns/{client_turn_id}/cancel`
- `GET /api/sessions/{session_id}/settings`
- `PATCH /api/sessions/{session_id}/settings/{key}`

阶段 2C 的导入候选接口仍为：

- `POST /api/imports/local-storage/preview`
- `POST /api/imports/local-storage/commit`
- `GET /api/imports/{import_id}`

所有写接口都由服务端校验字段和权限。客户端提供的 `client_id` 只用于幂等，不作为授权凭据。

### 7.3 真实模型与 OpenBrain

阶段 3 的模型请求应遵守：

1. 服务端保存用户消息。
2. 服务端从 SQLite 读取必要上下文。
3. Provider 调用真实模型。
4. 服务端保存最终回复。
5. 前端收到最终消息或稳定事件。

原始聊天、摘要和长期记忆是三套不同数据。OpenBrain、摘要压缩、向量检索、模型路由、token 统计和 Prompt Cache 不进入本阶段实现。

不保存模型隐藏思维过程。以后需要“沈砚在做什么”时，应保存明确设计的可展示状态或简短行动说明。

### 7.4 阶段 3.5｜OpenBrain 记忆底座与接入

OpenBrain（OB）必须作为独立仓库或独立模块、独立进程部署，不能和家的聊天数据库揉成一个进程或把 OB 数据表直接塞进本项目。家通过稳定的 Adapter + API 接入；若以后 MCP 的权限、审计和故障边界更合适，可在 Adapter 后增加 MCP，但聊天主流程不能直接依赖 OB 内部实现。

边界固定为：

- 家的 SQLite 永远保存原始聊天，并作为真实来源。
- OB 只保存或生成派生记忆、摘要、检索结果和联想；不能替代原始聊天。
- 每条派生记忆必须保留来源追踪，至少能定位会话、消息范围、生成版本和时间。
- 记忆必须支持查看、修订、删除和重新索引。
- 原消息被修订、撤回、软删除或彻底清除后，家通过事件或任务通知 OB 更新；通知失败进入可重试队列，不能静默失联。
- OB 故障、超时、维护或关闭时，普通聊天必须正常降级运行，只是暂时不使用长期记忆增强。
- OB 数据单独备份，但不能替代聊天数据库与附件备份。

阶段 4 再使用这套能力实现长期陪伴、结构化 AI 状态、主动消息和推送；阶段 3 的真实聊天接入不以 OB 完成为前置条件。

## 8. 两份教程的方案取舍

### 8.1 直接采用

- 明确会话、消息、设置各自职责。
- 把原始消息、摘要、向量索引和 OB 派生记忆分开。
- 建立完整请求生命周期：先保存用户消息，再读取上下文、调用 Provider、保存回复并处理失败恢复。
- 为数据库、API、部署与恢复建立可重复验收清单。
- 保留 PWA、Web Push、定时任务、主动消息和备份能力在路线图中。

### 8.2 调整后采用

- 上下文压缩、近期原文和缓存会保留思路，但原文永不因压缩删除；具体阈值等真实模型和成本数据出现后再定。
- Provider 路由、token 用量和 Prompt Cache 需要统一服务层，但阶段 3 才实现。
- PWA、Web Push 和定时任务采用现有 React + Vite + FastAPI + VPS 路线，不照抄教程的托管平台或进程管理命令。
- 向量、BM25 和关系图谱的需求先交给 OB 边界评估；只有 OB 明确不能覆盖且有真实检索问题时，家才单独实现。

### 8.3 推迟到后续阶段

- 摘要压缩、向量检索、模型路由、token 统计和 Prompt Cache：阶段 3 或 3.5。
- 长期记忆、结构化状态、主动消息与推送：阶段 4。
- PWA 离线与更新策略、语音和更复杂交互：阶段 5。

### 8.4 明确不采用

- 不改用 Supabase、Flask 或 Node 后端，不为教程拆成两个仓库。
- 不把 Base64、Data URL、图片、视频或文件实体写进 SQLite。
- 不保存模型隐藏思维过程。
- 不在压缩或记忆生成后删除原始聊天。
- 不把同机备份当作唯一备份。
- 不使用应用启动时 `create_all`、`nohup + fuser` 或假定所有迁移都能安全自动 downgrade 的方案。

## 9. 风险排序

### 高

- 写入失败被静默吞掉，可能造成聊天数据无提示丢失。
- 图片、视频和自定义背景以 Data URL 写入 `localStorage`，很容易触及容量上限。
- 消息数组没有整体 schema 版本，key 中的 `v1` 不能替代正式迁移记录。
- 当前只有一整条消息数组，没有会话边界和稳定分页。

### 中

- 消息 ID 由时间和 `Math.random()` 生成，不适合作为服务端唯一 ID。
- 删除、撤回、重新生成目前直接修改或截断本地数组，服务端化后需要明确审计语义。
- 文件消息没有文件实体，容易让人误以为已持久化。
- 引用目标被删除后没有正式规则。

### 低

- `clearGeneration()` 写 `null` 而不是移除 key。
- 设置对象没有独立 schema 版本。
- 当前本地时间字段没有统一命名和范围校验。

## 10. 已替项目确定的选择

- 初期仍使用 SQLite，不改 Supabase 或 PostgreSQL。
- 继续单仓库、React + Vite + FastAPI，不重写现有前后端。
- 首期界面只使用一个默认会话，数据库保留多会话结构。
- 聊天与同步设置以服务端为权威；草稿和生成恢复留本机。
- 媒体实体放 SQLite 外；数据库只存元数据和引用。
- 删除采用软删除；撤回和重新生成保留可恢复记录。
- 旧聊天默认走“导出归档 → 预检 → 幂等导入 → 核对 → 可选清理”，绝不先删本地数据。
- 原始聊天不因摘要、压缩或长期记忆而删除。
- 第一版不增加向量模型、BM25、关系图谱、MCP、双模型压缩、API 网关或 PWA。
- SQLite 迁移采用项目内轻量编号 SQL 运行器，不引入 Alembic；已应用迁移不可修改。
- 已应用迁移需要撤销时优先新增补偿迁移，灾难恢复依赖迁移前一致性备份，不承诺通用自动 downgrade。
- OpenBrain 安排在阶段 3.5，以独立模块和进程通过 Adapter + API 接入；OB 故障不能阻断普通聊天。

## 11. 下一步施工建议

当前停在 2B-3B1 本地实现完成、等待验收：

1. 验收 `0003_message_authority.sql` 的前向升级与失败回滚，以及旧 `0002` schema 的启动拒绝。
2. 验收 turn 两笔事务、`attempt_no` 隔离、重试／取消竞态、过期恢复、完整回复批次重新生成、消息动作与隐私搜索。
3. 授权后上传并合并 2B-3B1；合并验收前不得开始 2B-3B2。
4. 2B-3B2 只切换前端消息 Repository 和主时间线权威，不导入旧本机记录，不开始附件或真实模型。

`attachments`、`import_batches`、导入来源字段和加密异地备份继续按后续独立施工包实现。旧 `localStorage`、附件、真实模型和前端消息权威均未在 2B-3B1 中改变。
