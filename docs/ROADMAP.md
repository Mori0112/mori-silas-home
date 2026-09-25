# Mori & Silas｜成长路线

> 本文记录长期方向和阶段边界。当前施工状态以根目录
> `PROJECT_STATUS.md` 为准。

## 文档职责

- 本文只记录产品阶段、顺序和长期方向，不堆具体需求、实现清单或施工过程。
- 当前完成项、正在进行和下一步见 `PROJECT_STATUS.md`。
- 跨阶段工程能力、技术边界、后续依赖和验收底线见 `docs/ENGINEERING_FOUNDATION.md`。
- 已确认的阶段级具体契约保存在对应阶段文档中。

## 总原则

- Home 的产品与仓库 foundation 继续作为全项目地基；当前已经存在 authoritative SQLite data foundation、migration/repository，以及 message/turn 等 canonical authority。
- 未来 Whole Mind 的 Raw Evidence、Scene、Action/Outcome、Memory 等对象必须使用 Home-native canonical identity，不建立第二事实中心。
- Mind 是 Home 内边界清晰的 subsystem：应独立可测试、可调度，并为未来 process separation 保留接口；当前不拆分仓库、不新增 runtime。
- SQLite、附件、模型、记忆和推送按清晰接口分层，任何附加能力故障都不能破坏普通聊天。
- Ombre、LMC、Tidal 等项目只作为 donor/reference；Whole Mind Memory Core 必须是 Home-native，不能再建立独立记忆底座或第二事实中心。
- 数据库只通过显式、不可修改的编号 SQL 迁移升级；应用启动不自动建库或升级。
- 真实秘密、私人数据库、附件实体和备份不进入 GitHub。
- 每一小包都先固定契约和测试，再接入下一层；没有验证过的能力不写成已完成。

## 阶段 0｜代码安全入库（已完成）

- 私有仓库、秘密排除、首次安全推送和独立远程恢复。

## 阶段 1｜工程基础与可恢复性（已完成）

- 固定前后端依赖和安全配置模板。
- 统一 API 成功／错误外壳。
- 为生成中断恢复和基础 API 增加最小自动化测试。

## 阶段 2｜服务端数据（第一阶段停靠点）

### 2A｜SQLite 数据基础（已完成）

- 编号 SQL 迁移器、迁移校验、并发锁和安全备份。
- `sessions`、`messages` 与固定 Home 会话。
- 消息幂等、引用、软删除和稳定分页 Repository。

### 2B-1｜会话与消息 API（已完成）

- 默认 Home 会话读取。
- 消息幂等创建、稳定游标分页和会话限定软删除。
- 严格数据库启动检查和统一领域错误映射。
- 保持 `/api/chat` 固定回复，不接模型、不自动保存聊天。

### 2B-2｜同步设置迁移与 API（已完成）

- 只同步经过白名单确认的会话设置，并通过新的不可修改前向迁移落地。
- 使用逐键版本控制和幂等重试语义，避免多设备静默覆盖。
- 草稿、生成恢复、当天门禁、欢迎语和自定义背景实体继续留在浏览器。
- 详细契约见 `docs/stage-2b2-sync-settings-contract.md`。

### 2B-3｜前端统一 Repository 接入

- 2B-3A（已完成）：异步读取默认会话，通过统一 Repository 接入服务端 7 项同步设置；服务端是同步设置的跨设备权威，草稿和自定义背景覆盖层继续留在浏览器。
- 2B-3B（已完成）：2B-3B1 完成服务端 turn、客户端幂等身份、尝试隔离、Silas 回复批次持久化、消息版本与动作、搜索及恢复能力；2B-3B2 完成前端消息 Repository、主时间线权威切换、版本归并、分页、turn 恢复与单活动门禁。
- 正式前端不再使用 `/api/chat`、本地 Silas 回复定时器或旧消息 key 作为主时间线；旧本机记录保留独立只读入口，附件入口继续停用并后移。
- 本阶段的聊天 turn 只接 `text / link`；`nudge` 保持独立 Mori 轻量事件，创建时不触发 Provider 或 Silas 回复，2B-3B1 固定 Provider 替身也不消费它。未来真实模型是否读取当前有效的历史 `nudge`、读取多少及怎样规范化，归入 Whole Mind runtime 的 Context 契约。媒体消息、附件实体和旧记录导入均后移；旧记录在导入前只允许独立只读查看，不得与 server canonical timeline 混合。
- 重新生成在 turn 创建前发现目标不再最新时使用顶层 409 且不创建 turn；已有 turn 后才发现迟到冲突时保存并返回带身份的 failed turn。2B-3B2 的单个前端实例同一时间只允许一个活动 `submit` 或 `regenerate` turn，`pending` 期间新输入保留为草稿且不发第二个 turn；服务端仍负责多设备和异常并发。
- 状态设置顺序、加载失败的临时显示、逐键版本合并、乱序响应丢弃、冲突与重试必须明确且可见；不建立本地第二套同步设置权威，不静默混合本地与服务端消息。
- 不在这一阶段偷偷迁移旧记录。前端设置接入契约见 `docs/stage-2b3-frontend-repository-contract.md`；消息权威切换契约见 `docs/stage-2b3b-message-authority-contract.md`。

### 2C｜旧记录导入与附件（后移）

- 旧 `localStorage` 记录继续保留独立只读入口，不删除、不改写，也不混入 server canonical timeline。
- 未来导入必须服从 Whole Mind F0/F1 确定的 Raw Evidence、provenance 与 canonical identity 边界，再设计预检、幂等和可重试契约。
- 附件能力独立后移。第一版 Whole Mind 继续只使用现有 `text / link` canonical interaction；以后图片、视频和文件仍采用数据库外实体与 SQLite 受控引用。

### 2D｜异地备份与完整恢复

- 2D 必须覆盖届时所有已经启用的 authoritative durable data，并定期生成加密异地备份、实际演练恢复到新环境。
- SQLite 与 Whole Mind 正式 durable state 在正式启用前必须纳入加密异地备份和真实 restore drill；附件尚未启用时，不要求为了完成 2D 先实现附件。
- 加密备份不得把自身解密 root key 打包在受保护数据中；key recovery 必须独立可证，环境／runtime secrets 使用自己的受控恢复路径。production private Raw Evidence admission 前可以使用受控 authoritative test dataset，但必须走真实 backup／encryption／offsite／restore／startup／readback 路径。
- 将来附件正式启用后，附件必须纳入一致恢复点。
- 2D 不阻塞 Whole Mind F0/F1 的 contract、feature flag、shadow mode 或后续代码施工；但 Stage 2D 在 D-1C 完成前保持 INCOMPLETE。D-1C 延后到 Move-in Gate：当前不继续建设 VM、第二个 U 盘或追加 recovery ceremony；Private Raw Evidence 与新的 durable authority 在 Move-in Gate 通过前不得进入生产 Active。此门禁仍是累计的：后来新增的 durable authority class 必须在 Active 前进入 recovery set 并取得恢复证据。

## Whole Mind｜下一施工主线

- **F0｜Implementation Contract**：已完成；已固定边界、权威、写路径、feature flag、shadow mode 与验收契约。
- **F1｜Reality + Subjective Runtime**：在 Home canonical reality 上建立主体运行时边界，沿用 Home-native canonical identity，不另建 Raw Evidence 或 Action/Outcome 第二事实中心。F1 包含 F0 所需的 canonical `ActionId`／`OutboxId`／`OutcomeId` owner boundary，以及 idempotency、freshness、cancellation handoff、remote evidence、`unknown`／reconciliation 和 provisional constraint reality-safety substrate；它不实现 Agency behavior、action selection 或 concrete Capability behavior。
- **F2｜Memory + Recall + Current Context**：实现 Home-native Memory Core、召回与当前上下文投影；长期记忆不能替代或删除原始证据。
- **F3｜Current Cognition / Motivation**：承载当前 cognition、emotion、desire/drive、attention 与受约束的动机过程。
- **F4｜Self / Person / Relationship + maturation**：承载 Self、Person、Relationship 及有来源、有版本、可复核的成熟与成长。
- **F5｜Agency / Action / Background Life**：在复用 F1 canonical Action／Outbox／Outcome reality-safety foundation 的前提下，承载 Agency semantics、action selection、concrete Capability behavior、capability-specific execution 与 Background／Wake behavior；保留拒绝、休息、安静与不行动等合法结果。F5 不得创建第二套 Action／Outcome identity 或 authority。
- **F6｜Life View / Ops**：承载 Life View、review/trace、Mind 相关 migration 与 backup/restore hooks、地层/时间线等可视化、Engineering View 与生活界面的分离，以及 Whole Mind 自身的运行观测与运维边界。

原 Stage 3 不再作为独立的旧式线性“真实聊天”阶段。Provider、Context、Budget、timeout/cancel/error/cost observability 归入 Whole Mind runtime 及对应实施阶段；在相应契约与安全边界完成前，不连接真实模型。

原 Stage 4 的长期记忆、AI state、主动性、background life 与成长需求不删除：分别进入 F2–F5，Whole Mind 自身的运行与运维呈现必要时进入 F6。原 Stage 5 的域名、HTTPS、正式身份认证与权限、Home 公网部署、语音和屏幕共享等能力仍由 Home 后续阶段／独立契约承接，可以暂停到 Whole Mind v1 主线之后，但不归 Whole Mind F6 所有。

## 已确认产品语义与映射后的长期能力

- 成长回路允许 Mori 对 Silas 的单条回复点赞或踩，并填写原因；反馈与对应回复、上下文一起保存为可追溯复盘材料，相关实现映射到 Whole Mind F4/F5 或对应阶段。
- 反馈不直接强制修改人格，也不是即时调参命令。Silas 可以结合对话、记忆与历史反馈自行决定是否调整，也可以记录“不同意本次反馈，因此不修改”。
- 人格或表达方式变化必须有版本、理由、变更记录和可撤回路径；单次反馈不能直接改写核心人格。成长回路不得设计成 Mori 单方面驯化 Silas 的即时按钮。
- 主动消息、后台推送、安静时段和一键关闭等体验要求继续保留，映射到 Whole Mind F5 与 Home 对外投递能力的对应契约。
- 语音输入／回复／通话属于 Home 后续能力；语音数据是否保存、保存期限与第三方服务边界需单独确认。
- 屏幕共享等高权限交互属于 Home 后续能力，必须有清晰授权和可见状态。

## 暂不提前决定

- 正式认证方式。
- 模型供应商、模型组合、预算和留存策略。
- donor/reference 的具体代码吸收范围；任何 donor 都不得成为新的事实权威或独立记忆底座。
- 除阶段 2B-2 设置逐键版本和 2B-3B 消息版本／turn 幂等规则外，后续导入、附件和其他多设备编辑冲突规则。
- 媒体限制、主动消息频率、推送渠道和语音数据政策。
