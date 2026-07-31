# Mori & Silas｜阶段 2B-2 同步设置契约

> 状态：已实现。
> 施工基线：`main` at `8299ae53a912a5f27391011f60ca1ba15e78489c`。
> 范围：同步设置迁移、Repository 与 HTTP API；不接前端、不迁移旧 `localStorage`、不实现附件或真实模型。  
> 本文是阶段 2B-2 的最终契约；与 `docs/stage-2-server-data-design.md` 第 5.5 节中的通用 `settings(scope, scope_id)` 候选方案发生冲突时，以本文为准。

## 1. 目标

阶段 2B-2 只建立“默认 Home 会话的同步设置”服务端契约，为阶段 2B-3 的前端 Repository 接入提供稳定接口。

本阶段必须做到：

- 设置以服务端 SQLite 为跨设备权威来源；
- 每个设置键独立读取、校验、更新和版本控制；
- 多设备并发修改不会静默覆盖；
- 相同值的网络重试不重复递增版本；
- 读取默认值不创建数据库记录；
- 任何错误响应都不泄露设置正文、SQL、数据库路径或内部异常。

## 2. 同步白名单

首批只同步以下 7 个字段：

| key | 默认值 | 允许值 |
| --- | --- | --- |
| `remark` | `""` | 单行字符串，去除首尾空白，最长 64 个字符 |
| `backgroundId` | `"default"` | `default`、`linen`、`paper`、`warm` |
| `nudgeSuffix` | `""` | 单行字符串，去除首尾空白，最长 64 个字符 |
| `muted` | `false` | 严格布尔值 |
| `aiStatus` | `"在家"` | `在家`、`出门`、`忙碌`、`睡觉`、`看书`、`听歌`、`运动`、`发呆`、`心情不错`、`有点烦`、`想你`、`勿扰` |
| `userStatus` | `"在家"` | `在家`、`忙碌`、`休息中`、`想安静`、`心情不错`、`自定义` |
| `userCustomStatus` | `""` | 单行字符串，去除首尾空白，最长 64 个字符 |

所有字符串允许中文、英文、数字、标点和 emoji，但拒绝 Unicode
`Cc` 控制字符、`Zl` 行分隔符和 `Zp` 段落分隔符；不笼统拒绝
`Cf` 格式字符，以保留 emoji 所需的 ZWJ。

`aiStatus` 在本阶段仍按现有手动状态同步；阶段 4 引入结构化 AI 状态时，必须通过新迁移与新模型演进，不能静默改变本接口语义。

## 3. 明确排除

以下内容不进入阶段 2B-2：

- `customBackground`：当前是 Data URL，只留在浏览器；
- `backgroundAttachmentId`：附件表尚未存在，留到阶段 2C；
- `backgroundId = "custom"`：服务端拒绝，阶段 2B-3 将本地自定义背景作为浏览器覆盖层处理；
- 输入草稿、生成恢复事务、当天门禁、最近欢迎语；
- 页面、菜单、滚动位置和请求控制器等临时状态；
- 旧 `localStorage` 设置的自动导入；
- 批量设置更新、附件、认证、真实模型、OpenBrain、推送和部署。

## 4. 数据库迁移

新增不可修改的前向迁移：

```text
backend/app/db/migrations/0002_session_settings.sql
```

不得修改 `0001_initial.sql`。

表固定为：

```sql
CREATE TABLE session_settings (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    key TEXT NOT NULL CHECK (length(key) BETWEEN 1 AND 64),
    value_json TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    updated_at_ms INTEGER NOT NULL,
    PRIMARY KEY (session_id, key)
);
```

选择 `session_settings` 而不是多态 `settings(scope, scope_id)`，原因是本阶段只有会话级设置：明确表名可以保留真实外键、减少无用抽象，并避免以后为全局设置复用一个无法正确表达外键的多态表。将来出现真正的账号级或全局设置时，再用新迁移增加独立表。

迁移不预写默认行。默认值由设置契约层提供；只有用户真正修改设置时才写入数据库。

`value_json` 只保存经过逐键校验后的 JSON 标量字符串或布尔值，并以稳定、紧凑、禁止 NaN 的格式序列化。不要把任意 JSON 对象原样写入。

## 5. Repository 语义

新增设置契约模块，集中保存白名单、默认值、枚举和规范化规则，不能把同一套常量散落在路由、模型和 Repository 中。

Repository 至少提供：

- 读取某会话全部已保存设置；
- 读取单个设置；
- 在事务内按期望版本更新单个设置。

返回记录至少包含：

- `session_id`
- `key`
- 已解析的 `value`
- `version`
- `updated_at_ms`

写入必须使用 `BEGIN IMMEDIATE`，在同一事务中完成读取、版本判断和插入／更新。

### 5.1 默认值

数据库不存在某个键时：

- 有效值取白名单默认值；
- `version = 0`；
- `updated_at_ms = null`；
- `persisted = false`；
- GET 不得因此插入默认行。

### 5.2 乐观并发与幂等重试

PATCH 请求必须携带 `expected_version`：

- 未保存过的键当前版本视为 `0`；
- 请求值经过规范化后若与当前有效值相同，返回当前结果、`changed = false`，不写库、不递增版本；即使这是携带旧版本的相同值重试，也视为安全重放；
- 请求值不同且 `expected_version` 不等于当前版本时，返回冲突，原值不变；
- 请求值不同且版本匹配时，写入并把版本增加 1；
- 首次写入版本为 1；
- 服务端生成 `updated_at_ms`，客户端不能指定。

不同值的并发写入只能有一个成功，另一个必须得到稳定冲突，不能最后写入者静默覆盖。

### 5.3 损坏数据

已保存白名单键出现以下情况时，读取必须失败关闭并映射为私有的 `503 DATASTORE_UNAVAILABLE`：

- `value_json` 不是合法 JSON；
- JSON 类型不符合该键；
- 字符串或枚举值不再满足契约；
- `version` 或时间字段异常。

响应和日志中不得包含原始设置值或数据库路径。

## 6. HTTP API

继续使用现有 `ok / data / error` 外壳。

### 6.1 读取全部设置

```http
GET /api/sessions/{session_id}/settings
```

成功返回固定白名单顺序的 7 个项目：

```json
{
  "ok": true,
  "data": {
    "items": [
      {
        "key": "remark",
        "value": "",
        "version": 0,
        "updated_at_ms": null,
        "persisted": false
      }
    ]
  },
  "error": null
}
```

返回默认值时不得写数据库。不存在或已归档的会话继续使用现有 `404 SESSION_NOT_FOUND`。

### 6.2 更新单个设置

```http
PATCH /api/sessions/{session_id}/settings/{key}
```

请求：

```json
{
  "value": "沈砚",
  "expected_version": 0
}
```

要求：

- 请求对象禁止额外字段；
- `value` 只接受严格字符串或严格布尔值，不接受数字、数组、对象或字符串形式的布尔值；
- `expected_version` 为严格整数，范围 `0..9223372036854775807`，布尔值不算整数；
- 逐键规范化和校验在服务端完成。

成功返回：

```json
{
  "ok": true,
  "data": {
    "setting": {
      "key": "remark",
      "value": "沈砚",
      "version": 1,
      "updated_at_ms": 1785416400000,
      "persisted": true
    },
    "changed": true
  },
  "error": null
}
```

相同值重试返回 HTTP 200、`changed = false`，版本和时间不变。

### 6.3 稳定错误

- 请求结构、JSON 类型、额外字段或 `expected_version` 非法：HTTP 422，沿用全局 `VALIDATION_ERROR`；
- 不支持的键：HTTP 400，`SETTING_KEY_NOT_SUPPORTED`；
- 键存在，但规范化后的值违反该键长度、控制字符或枚举规则：HTTP 422，`INVALID_SETTING_VALUE`；
- 不同值且版本冲突：HTTP 409，`SETTING_VERSION_CONFLICT`；
- 会话不存在：HTTP 404，`SESSION_NOT_FOUND`；
- SQLite 或已保存设置损坏：HTTP 503，`DATASTORE_UNAVAILABLE`。

错误正文只返回稳定中文提示，不返回设置值、请求正文、SQL、路径或底层异常。

## 7. 测试要求

### 7.1 迁移

- 全新数据库一次应用 `0001` 与 `0002`，创建 `session_settings`；
- 从仅有 `0001` 的数据库升级到 `0002`，已有会话与消息完全保留；
- 重复升级不产生变化；
- `0002` 校验值被修改时拒绝启动／升级；
- 仓库已有 `0002` 而数据库仍停在 `0001` 时，应用启动失败且不自动迁移；
- 迁移失败完整回滚，不留下半张表或迁移记录。

### 7.2 Repository

- 无记录时返回默认值且不创建行；
- 每个白名单键可写入和读取；
- 首次写入版本 1，后续变化递增；
- 相同值不递增版本、不改变时间；
- stale version + 不同值冲突且原值不变；
- 两个并发不同值写入只有一个成功；并发测试至少重复 20 次；
- 会话隔离和外键生效；
- 损坏 JSON、错误类型和非法枚举失败关闭。

### 7.3 API

- GET 返回完整 7 键、固定顺序、正确默认值与版本 0；
- GET 不创建设置行；
- PATCH 覆盖全部合法键和值；
- 未知键、`customBackground`、`backgroundAttachmentId` 和 `backgroundId = "custom"` 均被拒绝；
- 错误 JSON 类型、额外字段和非法版本返回全局 `VALIDATION_ERROR`；
- 超长字符串、控制字符和未知枚举返回 `INVALID_SETTING_VALUE`；
- 版本冲突、相同值重试、会话不存在和数据库异常使用稳定状态码与错误码；
- 错误响应不包含提交值、SQL 或数据库路径；
- 每个请求的 SQLite 连接仍按请求关闭。

## 8. 施工边界与验收

本包允许修改：

- `0002_session_settings.sql`
- 设置契约、Repository、API 模型与路由
- 对应后端测试
- `README.md`、`PROJECT_STATUS.md` 和必要的阶段文档

本包禁止：

- 修改 `0001_initial.sql`；
- 修改前端运行逻辑或接入服务端设置；
- 自动迁移现有 `localStorage`；
- 增加附件表或接受 Data URL；
- 修改 `/api/chat`、接入真实模型、认证、OpenBrain、推送或部署；
- 标记 PR Ready、合并、删除分支或开始 2B-3，除非 Chat 验收后明确下令。

验收至少运行：

```powershell
cd backend
./.venv/Scripts/python.exe -m unittest discover -s tests -v
./.venv/Scripts/python.exe -m compileall -q app tests
cd ..
pnpm run test:frontend
pnpm run build
```

必须从远程施工分支的干净检出环境安装依赖和执行全部验证，不复用原施工目录的未提交文件或缓存。最终创建 Draft PR，并在 PR 描述中写清迁移、API 契约、并发语义、边界和实际测试结果。
