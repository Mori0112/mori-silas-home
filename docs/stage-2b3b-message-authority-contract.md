# 阶段 2B-3B｜消息权威切换契约

> 状态：产品与技术契约已固定；2B-3B1 与 2B-3B2 均已完成。
> 基线：`main` `9c85d45438f3d1a66417b56d957c4ec6bc2f79e1`。
> 本文是 2B-3B1 与 2B-3B2 的最终阶段契约；旧文档或现有临时前端行为与本文冲突时，以本文为准。
> 2B-3B1 与 2B-3B2 已保持独立施工和验收；下一步为阶段 2C。

## 1. 目标与分包

2B-3B 的目标是把 Home 主时间线的消息权威从浏览器切换到服务端，同时保留失败恢复、幂等、并发安全、原始记录和明确的旧记录边界。

施工必须拆成两个独立包：

### 1.1 2B-3B1｜服务端消息能力补齐

只实现并验收：

- 不可修改的前向迁移；
- 服务端 turn 记录与状态机；
- Mori 消息先保存、Silas 回复由服务端编排并保存；
- 收藏、撤回、删除和重新生成的服务端资源语义；
- 消息版本、幂等、并发和稳定排序；
- 服务端消息搜索；
- turn 查询、重试和取消；
- 私密错误映射和独立后端测试。

2B-3B1 不修改前端消息权威，不接真实 Provider，不开始旧数据导入或附件。

### 1.2 2B-3B2｜前端消息 Repository 与权威切换

只能在 2B-3B1 合并验收后开始，并只实现：

- 将统一 Repository 的消息方法接到已经验收的服务端能力；
- 从服务端加载、分页、搜索和操作主时间线；
- 发送时用临时界面消息承接等待状态，并按服务端 ID／版本归并；
- 用服务端 turn 记录恢复提交、失败、取消和重新生成；
- 将旧浏览器消息放进独立只读入口；
- 明确停用尚无服务端附件能力的本地媒体发送入口；
- 失败、冲突和乱序响应不回退本地消息权威。

## 2. 已有能力与必须补齐的差距

当前服务端已经具备：

- 固定 Home 会话；
- Mori `text / link / nudge` 消息创建；
- `session_id + client_id` 幂等创建；
- `(created_at_ms, id)` 稳定游标分页；
- 会话限定软删除；
- 消息表中的引用、收藏、撤回和软删除字段基础。

2B-3B1 补齐了受保护的 Silas 写入链路、turn、Provider 失败与中断恢复、消息动作、版本冲突、搜索和隐私过滤；当时明确留给 2B-3B2、现已完成的差距包括：

- 前端服务端消息 Repository 与主时间线权威切换；
- 浏览器活动 turn 恢复、单活动 turn 门禁与服务端版本归并；
- 旧本机记录与服务端时间线的界面隔离；
- 无服务端附件能力时对本地媒体发送入口的明确停用。

2B-3B2 施工时没有仅把现有 `GET /messages` 接到前端，也没有用 `/api/chat` 固定回复绕过服务端 turn 和恢复契约。

## 3. 固定产品决定

### 3.1 消息类型

2B-3B 主时间线只接受以下服务端消息记录：

- `text`；
- `link`；
- `nudge`。

其中只有 Mori 的 `text / link` 可以进入 `submit` turn，也只有它们可以触发 Provider。`nudge` 是独立的 Mori 轻量事件，继续通过独立 Mori 消息创建接口保存：创建 `nudge` 不创建 turn、不调用 Provider，也不伪造 Silas 拍一拍回复。2B-3B1 的固定 Provider 替身不消费 `nudge`；阶段 3 的真实模型上下文契约再决定当前有效的历史 `nudge` 是否进入上下文、读取多少条以及怎样规范化，本阶段不得把它永久排除。Provider 输出只能包含 `text / link`，不得返回 `nudge`。

`image / video / file`、Data URL、Blob、附件路径和 `backgroundAttachmentId` 均留到阶段 2C。2B-3B2 必须明确禁用新媒体发送入口并显示稳定说明，不能继续生成只在本地存在的主时间线媒体消息。

### 3.2 消息权威

- 2B-3B2 切换后，服务端消息、turn、消息版本和分页结果是 Home 主时间线唯一权威。
- 浏览器可以保存输入草稿、界面状态、活动 `client_turn_id` 与恢复所需的原请求副本，但这些记录不是消息权威。
- 服务端读取失败时显示失败和重试；不得回退旧浏览器消息作为主时间线。
- 不得静默拼接、去重或合并旧本机消息与服务端消息。

### 3.3 旧本机记录

- 2B-3B 不导入、不改写、不删除旧消息 `localStorage`。
- 检测到旧消息时，只提供明确标记的“旧本机记录（只读）”独立入口。
- 旧本机记录不参与服务端主时间线、服务端搜索、引用目标、Provider 上下文或消息操作。
- 旧 generation key 中的旧本地恢复事务只允许在“旧本机记录”范围恢复，不得混入服务端主时间线。
- 正式预检、幂等导入、来源标记和导入后清理继续属于阶段 2C。

### 3.4 重新生成

- 一次 Provider 返回并由同一个已完成 turn 保存的全部 Silas 消息组成一个“回复批次”；批次不是单条气泡，批内消息共享来源 `turn_id`。
- 只允许重新生成当前服务端时间线末尾最新一个已完成、仍可见的 Silas 回复批次。请求携带该批次最后一条 Silas 消息的 ID 和当前版本，服务端据此解析整个批次。
- 目标批次之后不得存在任何更新的可见消息，包括 Mori、Silas 或其他可见事件。第一笔事务在创建 turn 之前发现目标不是最新或版本冲突时，返回顶层 `409 REGENERATION_TARGET_NOT_LATEST` 且不创建 turn；第一笔事务已经成功、第二笔事务才发现新可见消息时，必须把当前尝试原子标为 `failed / REGENERATION_TARGET_NOT_LATEST`，返回带身份的 `200 OK` failed turn 资源，并保留旧批次、后续消息和原 `attempt_no` 对应的恢复身份。
- 不允许从 Mori、system、撤回、删除、失败、非最新或不属于当前会话的消息／批次重新生成。
- 重新生成不覆盖数据库原记录；成功后只软删除被替换批次中的 Silas 消息，`delete_reason = "regenerated"`，绝不删除后来的 Mori 消息、其他 turn 的消息或无关消息。
- 新的重新生成 turn 保存 `replaces_turn_id`，明确关联被替换批次的来源 turn；替代关系不靠客户端临时快照推断。
- 只有新回复完整保存成功后才能切换可见分支。
- Provider、响应契约、并发校验或数据库失败时，整个旧回复批次继续可见，不能留下部分替换结果。
- 不在 2B-3B 建立多分支浏览界面；软删除记录保留未来恢复和审计基础。

### 3.5 收藏、撤回与删除

- 收藏是单条消息的布尔状态更新，不改变正文、角色、类型或时间线位置。
- 撤回保留原始记录，但普通列表、搜索、日志和错误不得返回原始撤回内容；客户端只收到稳定撤回占位。
- 删除继续采用会话限定软删除，重复删除返回同一 tombstone，不产生新副作用。
- 被其他消息引用的记录删除或撤回后，引用关系保留；普通响应只返回“原消息已不可用”的私密占位，不返回原正文。
- 删除、撤回和重新生成产生的历史记录不得被摘要、搜索或未来 Provider 上下文读取。

## 4. 数据模型与迁移契约

2B-3B1 必须使用新的不可修改前向迁移；不得修改 `0001_initial.sql` 或 `0002_session_settings.sql`。

### 4.1 `turns`

新增 turn 记录，至少包含：

- `id`：服务端生成的 UUID，数据库主键；客户端不能指定、复用或本地生成该值；
- `client_turn_id`：客户端生成的 UUID，作为请求幂等身份；同一会话内满足 `UNIQUE(session_id, client_turn_id)`；
- `session_id`：真实外键；
- `kind`：`submit` 或 `regenerate`；
- `request_hash`：规范化语义载荷的稳定摘要；
- `status`：`pending / completed / failed / canceled`；
- `regenerate_from_message_id`：普通提交为 `NULL`；
- `expected_message_version`：重新生成目标版本，普通提交为 `NULL`；
- `replaces_turn_id`：重新生成时指向被替换回复批次的来源 turn，普通提交为 `NULL`；
- `error_code`：只保存稳定私密错误码，不保存 Provider 原始输出或底层异常；
- `attempt_no`：非负整数；每次原子进入 `pending` 都递增，Provider 调用必须捕获本次值；
- `attempt_started_at_ms / attempt_expires_at_ms`：当前尝试的服务端开始时间和受控失联期限；
- `created_at_ms / updated_at_ms / completed_at_ms / failed_at_ms / canceled_at_ms`。

`turns.id` 与 `client_turn_id` 职责严格分离：数据库外键使用服务端 `id`，POST、查询、恢复、幂等比较、重试和取消均使用 `client_turn_id` 定位资源。所有 turn 响应同时返回 `id` 与 `client_turn_id`；浏览器恢复记录必须保存原 `client_turn_id`，不得把服务端主键当成本地生成值。

`turns` 不保存请求正文副本、Provider 原始输出、搜索词、秘密或私人配置。为相同载荷比较所需的信息应使用规范化字段和稳定摘要；数据库内已保存的 Mori 消息是事实记录。尝试失联期限由服务端集中配置并受控，必须长于 Provider 的强制超时及提交余量，不接受客户端传入。

### 4.2 `messages`

通过同一前向迁移补齐：

- `turn_id`：可空外键；2B-3B turn 产生的 Mori 与 Silas 消息必须关联 turn；
- `version`：严格正整数，现有消息迁移后为 `1`；每次实际可见状态变化递增；
- 支撑真实查询和约束所必需的索引。

通过独立接口创建的 `nudge` 不属于聊天 turn，`turn_id` 必须为 `NULL`；它仍是服务端主时间线中的 Mori 轻量事件。创建时不得触发 Provider 或产生 Silas 回复，2B-3B1 的固定 Provider 替身也不消费它；未来真实模型是否读取历史 `nudge`，由阶段 3 的上下文契约决定。

现有 `client_id`、`role`、`type`、`content`、`status`、`reply_to_id`、`group_id`、`is_favorite`、`original_content`、时间和软删除字段继续复用。不得把正文塞入新增 JSON 审计字段，也不得为未确定能力预建通用事件系统。

### 4.3 稳定时间线顺序

- 展示顺序继续由 `(created_at_ms, id)` 决定，游标版本和方向保持兼容。
- 同一写事务内的批量消息必须按请求／Provider 返回顺序分配严格递增的服务端时间。
- 并发 turn 在 `BEGIN IMMEDIATE` 写入边界下取得唯一、稳定的服务端顺序；不得依赖客户端时间或随机 UUID 顺序决定批内顺序。
- `sessions.last_message_at_ms` 只随成功插入的最新消息单调前进。

## 5. turn 请求与资源契约

统一响应继续使用 `ok / data / error` 外壳，所有正文受现有 192 KiB 原始请求体上限和更严格的字段／语义载荷限制。

成功响应中的 turn 资源至少包含：

```json
{
  "turn": {
    "id": "server-generated-uuid",
    "client_turn_id": "client-generated-uuid",
    "session_id": "uuid",
    "kind": "submit",
    "status": "pending",
    "attempt_no": 1,
    "error_code": null,
    "replaces_turn_id": null,
    "created_at_ms": 0,
    "updated_at_ms": 0,
    "completed_at_ms": null,
    "failed_at_ms": null,
    "canceled_at_ms": null
  },
  "mori_messages": [],
  "silas_messages": [],
  "replayed": false,
  "recovery_required": false
}
```

时间示例中的 `0` 只表示字段形状，真实响应必须使用服务端合法时间。不得向客户端返回 `request_hash`、Provider 输出、尝试租约内部值或底层异常。

### 5.1 创建或重放 turn

```text
POST /api/sessions/{session_id}/turns
```

请求至少包含：

```json
{
  "client_turn_id": "uuid",
  "kind": "submit",
  "mori_messages": [
    {
      "client_id": "stable-client-id",
      "type": "text",
      "content": "...",
      "reply_to_id": null,
      "group_id": null,
      "metadata": {}
    }
  ],
  "regenerate_from_message_id": null,
  "expected_message_version": null
}
```

严格要求：

- 禁止额外字段和宽松类型转换；
- `client_turn_id` 是同一会话内的幂等键；消息 `client_id`、消息数组顺序和完整规范化语义载荷参与 `request_hash` 比较；
- `submit` 必须包含 1 至受控上限条 Mori 消息，且只能为 `text / link`；`nudge` 不得提交到 turn；
- `regenerate` 不接受新 Mori 消息，必须提供目标回复批次最后一条 Silas 消息 ID 和当前 `expected_message_version`；
- 身份、正式消息 ID、状态、版本和时间均由服务端生成；客户端不能写 Silas、system、`original_content`、删除或撤回字段；
- 相同 `client_turn_id` 与相同语义载荷重放返回原 turn 和已保存消息，不再次插入 Mori 消息、不重复保存 Silas 回复；
- 相同 `client_turn_id` 与不同语义载荷稳定返回 `409 TURN_IDEMPOTENCY_CONFLICT`；
- 已 `completed` 的相同重放返回原完成结果；已 `canceled` 的 turn 不允许复活。

### 5.2 查询 turn

```text
GET /api/sessions/{session_id}/turns/{client_turn_id}
```

按 `session_id + client_turn_id` 返回 turn 的稳定状态、私密错误码、已保存 Mori 消息和已保存 Silas 消息；响应同时包含服务端 `id` 与 `client_turn_id`。不得返回请求正文副本、Provider 原始输出或底层异常。

### 5.3 重试 turn

```text
POST /api/sessions/{session_id}/turns/{client_turn_id}/retry
```

- 请求只接受严格整数 `expected_attempt_no`，不得再次携带或改写原消息载荷；
- 只允许 `failed` 且当前 `attempt_no == expected_attempt_no` 的 turn 开始新尝试；
- 服务端必须依据原 turn 字段和数据库已保存的 Mori 消息重试，不能由客户端改写原载荷；
- 重试不会重复创建 Mori 消息；
- failed `regenerate` 在进入新一轮 `pending` 前必须重新校验原目标仍是最新可见完整回复批次且版本匹配；若仍不满足，保持原 turn 为 `failed / REGENERATION_TARGET_NOT_LATEST`、不递增 `attempt_no`、不调用 Provider，并以 `200 OK` 返回带身份的 failed turn 资源，不能短暂伪装成 `pending`；
- 获得执行权的重试原子递增 `attempt_no`、写入新的尝试期限并进入 `pending`；
- 同一 `expected_attempt_no` 的重复请求返回已开始的同一尝试，`replayed = true`，不得再次递增；只有客户端观察到新一轮 `failed` 后，才能携带新的 `expected_attempt_no` 明确开始下一次尝试；
- `completed`、不匹配的活动 `pending` 或 `canceled` 返回稳定状态／尝试冲突；
- 并发重试只能有一个尝试获得执行权。

### 5.4 取消 turn

```text
POST /api/sessions/{session_id}/turns/{client_turn_id}/cancel
```

- 请求只接受严格整数 `expected_attempt_no`；匹配当前尝试时原子执行 `pending -> canceled`；
- 相同 `expected_attempt_no` 的重复取消返回同一 canceled turn，`replayed = true`；
- `completed` 或 `failed` 不得伪装成取消成功；
- 客户端取消／中止 HTTP 连接本身不等于服务端已取消，必须以取消接口的服务端结果为准；
- 取消后到达的迟到 Provider 结果必须丢弃，不追加 Silas 回复；
- 已保存 Mori 消息保留。

### 5.5 成功响应与恢复语义

下表固定“HTTP 请求被正确处理”与“Provider 最终生成成功”是两层状态。只要 turn 与 Mori 消息已经可靠持久化，接口就必须返回带 `id`、`client_turn_id` 和当前状态的 turn 资源，不能用一个无 turn 身份的普通错误截断恢复路径。

| 情况 | HTTP | `replayed` | 返回语义 |
| --- | --- | --- | --- |
| 首次创建，当前请求内完成或发生稳定 Provider／响应契约失败 | `201 Created` | `false` | 返回完整 turn；Provider 成功为 `completed`，Provider 不可用或响应非法为 `failed` 并携带稳定 `error_code`；Mori 消息均返回。第二笔事务的重新生成迟到冲突按下方专门的 `200` 行处理 |
| 首次创建已提交第一笔事务，但当前请求不能安全完成后续编排 | `202 Accepted` | `false` | 返回 `pending` turn、已保存 Mori 消息和 `recovery_required = true`；前端随后按 `client_turn_id` 查询 |
| 相同载荷重放已完成、已失败或已取消的 turn | `200 OK` | `true` | 返回原终态和原消息，不重复任何副作用 |
| 相同载荷重放已存在的 `pending` turn | `202 Accepted` | `true` | 返回同一 `pending` turn，不启动第二个执行者 |
| `regenerate` 在第一笔事务创建 turn 前发现目标不是最新或版本冲突 | `409 Conflict` | 不适用 | 返回顶层 `REGENERATION_TARGET_NOT_LATEST`，不创建 turn、不调用 Provider |
| `regenerate` 已有可靠 turn，第二笔事务才发现目标不再最新 | `200 OK` | `false` | 原子返回 `failed / REGENERATION_TARGET_NOT_LATEST` turn；丢弃 Provider 结果，保留旧批次及其后全部消息；后续 GET 返回同一 failed turn |
| 相同 `client_turn_id` 重放上述 failed `regenerate` | `200 OK` | `true` | 返回同一 failed turn 与原消息，不重复调用 Provider 或改写时间线 |
| retry 首次获得下一尝试执行权，并在请求内完成或失败 | `200 OK` | `false` | 返回递增后的 `attempt_no`、终态和消息；失败不丢 Mori 消息 |
| failed `regenerate` retry 重新校验仍不是最新 | `200 OK` | `false` | 返回原 failed turn；不递增 `attempt_no`、不进入 `pending`、不调用 Provider |
| retry 已启动但尚未安全完成 | `202 Accepted` | `false` | 返回新 `pending` 尝试；前端继续 GET |
| 相同 `expected_attempt_no` 的 retry 重放 | 当前仍 `pending` 为 `202`，已终结为 `200` | `true` | 返回同一尝试，不再次递增 `attempt_no` |
| cancel 首次成功 | `200 OK` | `false` | 返回 `canceled` turn；不删除 Mori 消息 |
| 相同 `expected_attempt_no` 的 cancel 重放 | `200 OK` | `true` | 返回同一 `canceled` turn |

Provider 调用失败、Provider 返回非法结果、第二笔事务发现重新生成目标已过时，或第二笔事务暂时失败发生在第一笔事务成功之后时，不得返回一个没有 turn 身份的顶层错误。Provider 两类失败与重新生成迟到冲突应把匹配的当前尝试原子落为 `failed` 后按表返回；第二笔事务暂时不可完成且无法安全落为 `failed` 时返回带可靠 turn 身份的 `202 pending`，由 GET／失联恢复规则继续处理。只有第一笔事务创建 turn 前发现领域冲突才使用顶层 `409`；只有数据库不可用导致 turn 与 Mori 消息从未可靠持久化时，才返回没有 turn 资源的 `503 DATASTORE_UNAVAILABLE`。

## 6. 服务端编排与事务边界

外部 Provider 调用绝不能位于 SQLite 事务内。

### 6.1 第一笔事务

使用 `BEGIN IMMEDIATE`，原子完成：

1. 校验会话、`client_turn_id` 和 turn 幂等载荷；已有 turn 只按 5.1 的重放／冲突语义返回；
2. 对尚未创建 turn 的新 `regenerate`，根据目标批次最后一条 Silas 消息 ID 解析完整回复批次，确认它来自最新一个已完成且仍可见的 turn、版本匹配，并确认其后没有任何新可见消息；此时不删除旧批次，校验失败返回顶层 `409 REGENERATION_TARGET_NOT_LATEST` 且不创建 turn；
3. 生成服务端 `id` 并创建新 turn；
4. 对 `submit` 按数组顺序创建／重放 Mori `text / link` 消息；
5. 每次开始首次执行或新重试时原子递增 `attempt_no`，写入 `attempt_started_at_ms / attempt_expires_at_ms`，将 turn 置为 `pending` 并提交；
6. Provider 调用前捕获本次 `attempt_no`，后续任何完成、失败或取消写入都必须携带它进行条件校验。

只有第一笔事务成功后才能调用 Provider。第一笔事务失败不得留下半个 turn 或部分 Mori 批次。

### 6.2 Provider 调用

- 只读取服务端当前有效时间线构造本阶段输入；不读取旧本机记录、撤回原文、软删除内容或浏览器草稿；
- 独立 `nudge` 事件的创建不得触发 Provider；2B-3B1 的固定 Provider 替身不消费历史 `nudge`，但阶段 3 可以另行决定真实模型上下文是否读取当前有效的历史 `nudge`；
- 2B-3B1 使用可控的固定 Provider 替身／现有固定回复能力，不接真实模型，也不提前固定阶段 3 的完整上下文选择规则；
- Provider 必须返回受控数量的 `text / link` Silas 消息；`nudge` 不是合法 Provider 输出；
- 空列表、非法类型、超限、错误角色或错误结构映射为 `RESPONSE_CONTRACT_ERROR`；
- Provider 原始输出不得写日志或错误响应。

### 6.3 第二笔事务

使用新的 `BEGIN IMMEDIATE`，原子完成：

1. 重新读取 turn，并同时确认 `status = pending` 且 `attempt_no` 与本次 Provider 调用捕获值一致；
2. 重新校验重新生成目标批次的最后消息版本、来源 turn、完整批次范围和“其后没有任何新可见消息”条件；
3. 对重新生成，成功时只软删除被替换批次中的 Silas 消息；若出现任何后续可见消息，原子将当前尝试置为 `failed / REGENERATION_TARGET_NOT_LATEST`，丢弃 Provider 结果且不删除任何消息，并以 `200 OK` 返回带 `id / client_turn_id` 的 failed turn 资源；后续 GET 必须稳定返回该 failed 终态；
4. 按 Provider 顺序保存全部 Silas 消息，`role = "silas"`，关联同一 `turn_id`；
5. 将 turn 置为 `completed`；
6. 更新会话时间。

任何一步失败必须完整回滚：不能留下部分 Silas 回复，重新生成也不能隐藏旧回复。若 turn 已不再是本次 `pending / attempt_no`，该迟到结果必须直接丢弃，不得写消息、终态、错误码或时间。

### 6.4 失败和进程中断

- Provider 不可用：在独立短事务中仅当 `status = pending` 且 `attempt_no` 仍等于本次调用捕获值时，才将 turn 置为 `failed` 并保存稳定 `PROVIDER_UNAVAILABLE`；Mori 消息保留。
- Provider 响应非法：同样校验 `pending + attempt_no` 后置为 `failed`，保存 `RESPONSE_CONTRACT_ERROR`；Mori 消息保留。
- 完成、失败、取消和失联恢复的每一次写入都必须同时校验 `status` 与 `attempt_no`；任何不匹配的旧结果直接丢弃。因此第一次尝试的迟到成功或迟到失败都不能完成、污染或覆盖第二次尝试。
- 第二笔数据库事务失败：不追加部分回复，不改变旧可见分支；客户端通过 GET 看到 `pending` 或随后由恢复逻辑安全落为 `failed`。
- 进程在两笔事务之间崩溃：第一笔已提交的 Mori 消息和 turn 保留；恢复不得重复插入 Mori 消息，继续使用原 `client_turn_id`。
- 进程在 Provider 返回后、第二笔事务提交前崩溃：恢复可能重新调用 Provider，但只有当前 `attempt_no` 的一批服务端结果能被原子保存，不能产生重复 Silas 消息。
- 服务启动恢复和 turn 查询／重试／取消前的恢复检查必须识别 `attempt_expires_at_ms` 已过期的 `pending`。它只能以条件更新原子转换为 `failed`，保存 `TURN_ATTEMPT_INTERRUPTED`，随后才允许显式 retry；不能让失联 `pending` 永久挂起。
- 同一失联尝试的并发恢复只能有一个胜者；两个并发 retry 也只能有一个递增 `attempt_no` 并取得执行权。
- retry 与 cancel 并发时，`BEGIN IMMEDIATE` 事务中只能有一个合法状态转换胜出；败者按当前 turn 资源返回重放或稳定冲突，不能同时产生取消与完成结果。

## 7. 消息读取、分页与合并

现有消息分页继续使用：

```text
GET /api/sessions/{session_id}/messages
```

2B-3B1 响应补齐并固定：

- 每条消息包含严格正整数 `version` 和可空 `turn_id`；
- 正常列表不返回软删除消息；
- 撤回消息只返回撤回占位，绝不返回 `original_content`；
- 引用目标可见时返回受控预览；目标已撤回／删除／不存在时返回不可用占位，不返回原正文；
- 同一页和跨页继续按展示顺序返回；同毫秒、并发 turn、删除占位和版本更新不得造成重复或遗漏。

2B-3B2 合并规则：

- 按服务端消息 ID 去重；
- 同 ID 只接受版本不低于当前已确认版本的结果；
- 较旧分页、搜索或动作响应不得覆盖较新版本；
- 临时 Mori 消息按 `client_id` 替换为服务端消息；临时 Silas 等待状态按 `client_turn_id` 清除或替换；服务端 `turn.id` 只作为响应与消息外键身份接收，不由浏览器生成；
- 采用服务端返回的 ID、状态、版本、时间、正文和顺序，不保留本地生成的权威字段；
- 分页失败保留已确认页面并显示重试，不切换旧本机消息。

## 8. 消息动作 API

### 8.1 收藏

```text
PATCH /api/sessions/{session_id}/messages/{message_id}/favorite
```

请求：

```json
{
  "is_favorite": true,
  "expected_version": 1
}
```

- 实际变化递增 `version` 和 `updated_at_ms`；
- 相同目标值是安全重放，即使 `expected_version` 已旧也不递增；
- 不同目标值且版本旧返回 `409 MESSAGE_VERSION_CONFLICT`；
- 删除消息和不可操作状态返回稳定错误。

### 8.2 撤回

```text
POST /api/sessions/{session_id}/messages/{message_id}/recall
```

请求只含严格 `expected_version`：

- 第一次成功时保存一次原始内容、设置撤回状态／时间、写入稳定占位并递增版本；
- 相同撤回重放返回当前撤回结果，不再次改写原始内容或递增版本；
- 不同并发状态或旧版本返回稳定冲突；
- 对删除、失败、system 或其他不可操作消息返回 `MESSAGE_STATE_NOT_ACTIONABLE`。

### 8.3 删除

```text
DELETE /api/sessions/{session_id}/messages/{message_id}
```

- 继续采用服务端生成时间的会话限定软删除；
- 第一次成功返回 tombstone；重复请求返回同一 tombstone；
- 不存在或不属于会话统一返回私密 `MESSAGE_NOT_FOUND`；
- 引用该消息的其他记录不级联删除，列表和搜索使用不可用占位；
- 删除内容不再进入正常列表、搜索、Provider 上下文或未来记忆提取。

### 8.4 重新生成

重新生成统一使用 `POST /turns`，`kind = "regenerate"`，而不是客户端先删除消息再调用 `/api/chat`。

- 目标必须是最新已完成且仍可见的 Silas 回复批次，请求携带该批次最后一条 Silas 消息的 ID 与当前版本；服务端解析同一来源 turn 的完整批次；
- 第一笔和第二笔事务都必须确认该批次仍在时间线末尾，后面没有任何新可见消息；第一笔事务创建 turn 前失败使用顶层 `409 REGENERATION_TARGET_NOT_LATEST` 且不创建 turn，第二笔事务迟到失败则原子保存带身份的 `failed / REGENERATION_TARGET_NOT_LATEST` turn 并返回 `200 OK`；
- 成功时只软删除该 Silas 批次并保存新的替代 turn／回复批次；不得删除后来的 Mori 消息或无关消息；
- 新 turn 通过 `replaces_turn_id` 记录明确替代关系；
- 成功、相同 `client_turn_id` 重放、失败保留旧批次、非最新拒绝和并发版本冲突均按本文 turn 语义处理；已有 failed turn 的相同 POST 重放返回 `200 OK / replayed = true`，retry 进入 `pending` 前必须重新校验目标仍为最新；
- 客户端不得用旧 generation snapshot 覆盖服务端时间线。

## 9. 服务端搜索

```text
GET /api/sessions/{session_id}/messages/search
```

- 使用受控长度的 `query` 和版本化透明游标；空白、超长、额外参数或非法游标返回稳定校验错误；
- 只搜索当前会话、未删除且未撤回的当前可见 `text / link / nudge` 内容；
- 不搜索 `original_content`、删除内容、旧本机记录、Provider 原始输出或 metadata 中的任意私人字段；
- 返回消息使用与主列表相同的私密序列化和版本字段；
- 搜索词不得进入用户提示、日志、错误响应或持久化记录；
- 同毫秒结果、分页和并发版本更新必须稳定、不重不漏。

## 10. 前端恢复与界面状态

### 10.1 活动 turn 恢复记录

2B-3B2 可以在浏览器保存最小恢复记录：

- `client_turn_id`；
- 原 `POST /turns` 的规范请求副本；
- 记录版本和开始时间。

它只用于按客户端幂等身份重新定位服务端 turn，不是消息事实源，也不得把响应中的服务端 `id` 当成本地生成值。恢复时先按 `client_turn_id` GET turn：

1. `pending`：保持生成中界面，允许继续查询或取消，不追加本地回复；
2. `completed`：采用服务端 turn 与消息结果，按 ID／版本归并并清除活动记录；
3. `failed`：保留已保存 Mori 消息，使用原 `client_turn_id` 和当前 `attempt_no` 调用 retry；
4. `404`：仅表示第一笔事务可能从未成功，可使用原 `client_turn_id` 和原载荷重新 `POST /turns`；
5. `canceled`：清除活动状态，不追加回复；
6. 契约错误：停止自动重试，保留已确认服务端时间线并显示稳定错误。

### 10.2 单个前端实例的活动 turn 门禁

- 单个前端实例同一时间只允许一个活动的 `submit` 或 `regenerate` turn；服务端仍必须正确处理多设备竞争、网络重放和异常并发，现有并发 turn 稳定排序规则继续保留，两者不冲突。
- 活动 turn 为 `pending` 时，新输入继续保存在草稿中，但不得发送第二个 `POST /turns`；发送与重新生成入口必须禁用或显示稳定的“生成中”状态。
- 刷新后恢复到 `pending` 时沿用同一门禁，不得因页面重建绕过限制或丢失草稿。
- turn 到达 `completed / failed / canceled` 后可以恢复发送；用户发起取消时，必须等服务端确认 `canceled` 后才解除门禁。
- 门禁只约束当前前端实例的产品行为，不替代服务端的幂等、尝试隔离、取消竞态或多设备并发处理。

### 10.3 用户可见失败

- 创建 turn 在数据库可靠持久化前失败：临时 Mori 消息保持可重试，不伪装为服务端已保存；
- Mori 已保存但 Provider 失败：显示服务端 Mori 消息和 turn 失败／重试，不删除 Mori 消息；
- 已取得 `201/202` turn 资源时，前端必须保存返回的 `client_turn_id` 并继续查询；不得因 Provider 或第二笔事务失败丢失恢复身份；
- 动作失败：保留上一次服务端已确认消息版本和界面草稿；
- 版本冲突：刷新对应消息或页面并显示“消息已在其他位置更新，请重试”；
- 数据库或网络不可用：保留已确认服务端消息，不回退旧本机权威；
- 取消：只有服务端确认 `canceled` 后才退出生成状态；迟到结果不显示。

## 11. 错误与隐私

至少固定以下稳定错误码：

- `TURN_IDEMPOTENCY_CONFLICT`；
- `TURN_ATTEMPT_MISMATCH`；
- `TURN_ATTEMPT_INTERRUPTED`；
- `MESSAGE_VERSION_CONFLICT`；
- `REGENERATION_TARGET_NOT_LATEST`；
- `TURN_CANCELED`；
- `TURN_STATE_NOT_ACTIONABLE`；
- `MESSAGE_TYPE_NOT_SUPPORTED`；
- `MESSAGE_NOT_FOUND`；
- `PROVIDER_UNAVAILABLE`；
- `DATASTORE_UNAVAILABLE`；
- `RESPONSE_CONTRACT_ERROR`；
- 现有 `SESSION_NOT_FOUND`、`REPLY_TARGET_NOT_FOUND`、`REPLY_TARGET_SESSION_MISMATCH`、`INVALID_CURSOR`、`VALIDATION_ERROR` 和 `PAYLOAD_TOO_LARGE`。

状态码固定原则：

- 400：不支持的消息类型、非法游标等稳定领域输入错误；
- 404：会话、消息或按 `client_turn_id` 查询的 turn 不存在；
- 409：幂等载荷冲突、尝试号不匹配、消息版本冲突、turn 创建前发现的非最新重新生成、已取消或状态不可操作；
- 422：严格请求结构、类型、长度或语义校验失败；
- turn 已可靠保存后，Provider 不可用、响应非法或第二笔事务发现重新生成目标不再最新，都属于 turn 资源的 `failed` 终态，分别保存 `PROVIDER_UNAVAILABLE`、`RESPONSE_CONTRACT_ERROR` 或 `REGENERATION_TARGET_NOT_LATEST`，按 5.5 返回带身份的成功响应，不再使用顶层 `409/502/503`；
- `503 DATASTORE_UNAVAILABLE`：数据库不可用且没有任何可靠 turn 资源可返回；其他已经持久化的 turn 故障必须返回可恢复的 `201/202/200` turn 资源。

用户提示、日志和错误响应不得包含：

- 聊天正文；
- 原始撤回内容；
- 请求正文；
- 搜索词；
- Provider 原始输出；
- SQL；
- 数据库路径；
- 私人配置或秘密；
- 底层异常详情。

日志只允许稳定操作名、HTTP 状态、领域错误码、不含私人值的关联 ID 和耗时。不得打印完整请求、完整响应、message/turn 对象或 Provider 输出。

## 12. 2B-3B1 自动化验收矩阵

2B-3B1 必须有独立后端测试，至少覆盖：

- `turns.id` 由服务端生成，`client_turn_id` 由客户端生成且满足会话内唯一；请求、响应、查询、恢复和幂等比较使用正确身份；
- turn 首次创建、相同重放、不同载荷冲突，以及首次／重放／pending／failed 的 HTTP 状态、`replayed` 与资源形状；
- 同一 submit 批次内 `mori_messages[*].client_id` 必须唯一；无论重复消息内容相同或不同，都在进入数据库和 Provider 前返回 `422 VALIDATION_ERROR`，不创建 turn 或 Mori 消息；
- Mori 消息先保存且 Provider 失败不丢失；
- Provider 失败但 Mori 与 turn 已保存时仍返回 `id / client_turn_id`；只有无法持久化可靠 turn 时才返回无资源的 503；
- Silas 消息只能由服务端生成并保存；
- `nudge` 只经独立 Mori 消息接口保存，不创建 turn、不调用本次 Provider、不产生 Silas 回复；2B-3B1 固定 Provider 替身不消费它，测试不得据此证明它永远不能成为阶段 3 的历史上下文；Provider 输出 `nudge` 被拒绝；
- 每次进入 `pending` 递增 `attempt_no`，完成、失败、取消均校验本次尝试；
- 第一次尝试的迟到成功／失败不能完成或覆盖第二次尝试；取消与完成竞态只能有一个胜者；
- 第一次尝试的 Provider 异常或非法输出迟到时，若第二次尝试已是 `pending`，响应必须返回当前 attempt 身份、`202` 和 `recovery_required = true`，不得把新尝试误报成无需恢复；
- 进程／模拟崩溃发生在两笔事务之间后，过期 `pending` 原子恢复为 `failed / TURN_ATTEMPT_INTERRUPTED`，不会永久挂起；
- 两个并发 retry 只有一个取得执行权；相同 `expected_attempt_no` 的 retry／cancel 重放不产生第二次副作用；
- `pending / completed / failed / canceled` 合法状态转换；
- 取消后的迟到结果被丢弃；
- 批量 Mori 消息顺序；
- 并发 turn 稳定排序；
- 收藏成功、安全幂等重放和版本冲突；
- 撤回成功、安全幂等重放、版本冲突，以及正文和 link metadata 在撤回响应、列表、搜索、引用预览、turn 查询与重放资源中的完整隐藏；
- 删除幂等、会话隔离与引用占位；
- Provider 一次返回多条 Silas 消息时形成同一回复批次；
- 重新生成只解析和替换最新可见回复批次，成功只软删除该批次，失败保留整个旧批次；
- 第一笔事务创建 turn 前发现非最新返回顶层 `409` 且不创建 turn；第一笔与第二笔事务之间出现后续 Mori／Silas 消息时返回带身份的 `200 failed / REGENERATION_TARGET_NOT_LATEST` turn，丢弃 Provider 结果且不删除旧批次或后续消息；
- 上述 failed `regenerate` 的后续 GET 返回同一 failed 资源，相同 `client_turn_id` POST 重放返回同一 failed 资源及 `replayed = true`；retry 仍非最新时保持 failed，不递增 `attempt_no`、不进入 `pending`、不调用 Provider；
- 重新生成保存 `replaces_turn_id`，相同 `client_turn_id` 重放不重复替换；
- 服务端搜索不返回撤回原文或删除内容；
- turn GET、重试和取消路径；
- 临时／重复／迟到 Silas 结果只采用当前 `attempt_no` 的一个服务端结果；
- 旧列表或动作响应不能覆盖较新消息版本的契约数据；
- 不支持类型、消息不存在、会话不匹配、Provider 与数据库故障；
- 全部日志和错误不泄露聊天正文、搜索词、Provider 输出、SQL、路径、配置或异常；脱敏结构化访问日志完成前，受支持的 Uvicorn 启动方式必须关闭访问日志，未来代理也不得记录含搜索词的查询字符串。

迁移测试还必须覆盖：

- 全新数据库顺序执行全部迁移；
- 从当前 `0002` 数据库前向升级；
- 已有会话、消息、引用、收藏、撤回和软删除记录保持不变；
- 新消息版本与外键／索引正确；
- 重复升级幂等、checksum 修改拒绝、失败完整回滚；
- 应用停在旧 schema 时启动失败且不自动升级。

## 13. 2B-3B2 自动化验收矩阵

2B-3B2 必须有独立前端测试，至少覆盖：

- 初始化从服务端加载最新页，浏览器消息不进入主时间线；
- 服务端失败不回退本地消息权威；
- 分页、同 ID 去重和按版本合并；
- 临时 Mori 消息采用服务端结果且不重复；
- Silas 回复只采用 turn 的服务端结果；独立 `nudge` 不创建等待中的 Silas 状态；
- 单个前端实例在活动 `pending submit / regenerate` 期间第二次发送或重新生成不发请求，新输入草稿不丢失；刷新恢复到 `pending` 后仍执行同一门禁；
- `completed / failed / canceled` 或服务端确认取消后恢复发送与重新生成能力；
- 浏览器活动记录保存 `client_turn_id`，不会把服务端 `id` 当成本地生成值；
- 刷新后按 `client_turn_id` GET 恢复 `pending / completed / failed / canceled / 404`；
- failed 使用原 `client_turn_id + attempt_no` 重试；404 使用原 `client_turn_id` 和原载荷重新 POST；
- 首次创建、完成重放、已有 pending、Provider 失败、retry 和 cancel 的 `201/202/200`、`replayed` 与 turn 资源都按契约归并；
- 取消成功后退出生成，迟到结果不追加；
- 批量 Mori 消息顺序与并发 turn 排序；
- 收藏成功、幂等、冲突；
- 撤回成功、幂等、冲突和原文隐藏；
- 删除幂等与引用占位；
- 多消息回复批次的重新生成成功、失败保留完整旧批次、创建 turn 前顶层 409、已有 turn 后返回带身份 failed 资源、出现后续消息时拒绝和重复重放；
- 服务端搜索不返回撤回原文或删除内容；
- 主时间线不读取旧本地消息；
- 旧本机记录独立只读；
- 旧 generation key 只影响旧本机记录；
- 本地媒体发送入口明确停用；
- 旧响应不覆盖较新消息版本；
- 服务端故障不回退本地权威；
- 现有设置同步、草稿和生成恢复相关测试继续通过；
- 用户提示、控制台和错误对象不泄露私人内容。

测试使用临时数据库、可控 Provider／Repository／传输替身，不接真实私人数据、真实 Provider 或外部模型。

## 14. 后续施工边界

2B-3B1 与 2B-3B2 均已完成，不再作为待施工项。下一步阶段 2C 必须使用独立契约、分支和验收，只处理旧记录预检／导入与附件实体／受控存储；不得回写 `0003_message_authority.sql`，不得把旧本机记录自动混入服务端时间线，也不得顺手接入真实模型。

## 15. 当前稳定状态

- 2B-3A 已完成；
- 2B-3B 产品与技术契约已固定；
- 2B-3B1 已完成，服务端消息能力已经具备；
- 2B-3B2 已完成，服务端是正式前端消息、turn、版本、分页、动作与搜索权威；
- 旧本机记录保留独立只读入口，附件发送入口在主时间线中停用；
- 阶段 2B-3 与 2B-3B 整体已完成，下一步为阶段 2C；
- 2C、旧记录导入、附件和真实模型均未开始；
- 不因完成权威切换而宣称旧记录导入、附件服务端化或真实模型已经完成。

## 16. 2B-3B1 验证记录

2B-3B1 以临时数据库和可控 Provider 完成全量本地验证：后端 117 条、Python 编译检查、现有前端 41 条、前端生产构建、`git diff --check` 与禁止文件／秘密样式路径检查均通过。该验证不代表 2B-3B2、旧记录导入、附件、真实模型、生产日志或部署已经完成。

## 17. 2B-3B2 验证记录

2B-3B2 通过统一 Repository、纯函数与前端边界测试验证了服务端资源映射、会话／请求身份校验、分页／搜索、消息版本归并、临时 Mori 精确替换、turn 201／202／404 恢复、临时故障继续查询、retry／cancel、重新生成批次替换、消息动作、撤回与引用预览隐私、删除消息不复活、旧本机记录只读隔离和附件入口停用。完整本地结果为前端 93 条、后端回归 117 条、Python 编译检查及 50 模块生产构建全部通过；细目以 `PROJECT_STATUS.md` 的“最近一次验证”为准。该验证不代表 2C、旧记录导入、附件实体、真实模型、生产日志或部署已经完成。
