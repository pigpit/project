# 外贸工作台统一人工介入任务运行时实现报告

> 更新日期：2026-07-28 +08:00  
> 验收口径：本报告确认本地代码与自动化技术闭环，不代表真实浏览器视觉或生产环境验收。

## 1. 实现结论

新建外贸任务已统一进入 `TaskRuntime`。工作空间和客户门户读取同一任务权威状态，用户可以从对话或工作台暂停、取消、恢复、重试、补充要求并处理人工待办；补充要求会生成新计划版本，复用未受影响的有效检查点，从受影响步骤继续执行。

首期交付完成“询盘 → 报价草稿 → 内部审核 → 客户确认 → 跟进计划”的本地闭环。报价不会自动发布，邮件不会自动发送。旧 `WorkflowService` 和旧活动仍保留为观察/只读兼容来源，新任务不再使用 `trade_campaign / trade_stage_job` 作为权威模型。

## 2. 运行架构

```mermaid
flowchart LR
    C["对话消息"] --> B["任务绑定服务"]
    W["外贸工作台"] --> API["/api/tasks"]
    P["客户门户"] --> CAPI["/api/customer/tasks"]
    B --> CMD["TaskRuntime 命令服务"]
    API --> CMD
    CAPI --> SAFE["客户所有权与安全投影"] --> CMD
    CMD --> SM["服务端状态机"]
    SM --> REPO["TaskRuntime Repository"]
    REPO --> SQLITE["默认 SQLite WAL"]
    REPO -. "同构适配，未做真实验收" .-> MYSQL["MySQL"]
    WORKER["租约 Worker"] --> REPO
    WORKER --> EXEC["确定性步骤执行器"]
    EXEC --> CP["不可变 Checkpoint / Artifact"] --> REPO
    REPO --> EVENTS["单调 task.event"]
    EVENTS --> WS["WebSocket task.snapshot / task.event"]
    WS --> W
    WS --> P
```

权威边界如下：

- Repository 负责状态迁移、步骤依赖、租约、尝试、检查点、事件序号、指令、待办、产物和幂等结果。
- `TaskRuntimeWorker` 只领取依赖满足且任务允许执行的步骤；启动后会继续处理持久化的就绪步骤，并恢复已过期租约。
- 浏览器只呈现服务端快照和事件，不自行推导任务权威状态。
- 外贸 Skills 只提供业务规则、证据约束和输出契约；状态迁移不由提示词或 Skill 控制。

## 3. 持久化模型

SQLite 与 MySQL 迁移均定义以下核心实体：

| 实体 | 用途 |
|---|---|
| `task_instance` | tenant、owner/account、conversation、当前状态、计划版本、控制令牌和 ETag 版本 |
| `task_plan_revision` | 不可覆盖的计划版本、计划哈希和重规划差异 |
| `task_step` | 步骤依赖、执行器、风险级别、状态、租约和当前检查点 |
| `task_step_attempt` | 每次领取、Worker、输入/输出哈希、失败与租约过期审计 |
| `task_checkpoint` | 输入快照哈希、输出、产物引用、执行器版本和有效性 |
| `task_instruction` | 用户指令、actor、conversation、结构化变更和影响分析 |
| `task_human_action` | 缺失信息、内部审核和客户确认待办 |
| `task_artifact` | 文件哈希、可见级别和批准状态；下载时再次校验归属与 SHA-256 |
| `task_event` | 每任务严格递增的 sequence、安全载荷与内部载荷 |
| `task_resume_outbox` | 恢复命令的持久化、幂等调度记录 |
| `task_idempotency` | API 命令预占和结果缓存；预占后结果未知时失败关闭，不盲目重放 |

当前外部投递副作用未接入首期模板，因此没有自动报价发布或邮件发送。后续接入任一不可逆执行器时，必须扩展为独立的副作用 Outbox/Receipt，并对 `outcome_unknown` 转人工复核，不能复用普通步骤重试直接重发。

## 4. 状态机与人工介入

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running
    queued --> paused
    running --> pause_requested
    pause_requested --> paused: 安全边界保存 Checkpoint
    paused --> queued: 恢复
    running --> waiting_input
    running --> waiting_review
    running --> retry_wait
    retry_wait --> running
    retry_wait --> failed
    waiting_input --> replanning: 补充资料
    waiting_review --> replanning: 修改条件
    waiting_review --> queued: 人工批准或确认
    queued --> replanning
    running --> replanning
    paused --> replanning
    replanning --> queued
    replanning --> waiting_input
    replanning --> waiting_review
    running --> completed
    queued --> cancelled
    running --> cancelled
    paused --> cancelled
```

- `pause` 在尚未执行时直接进入 `paused`；运行中先进入 `pause_requested`，当前可恢复步骤完成最近安全边界和检查点后才进入 `paused`。
- `cancel` 终止当前任务后续执行，但不会删除已完成检查点、历史计划或产物审计记录。
- `resume` 只允许从 `paused` 恢复；不能绕过 `waiting_input` 或 `waiting_review`。
- 可重试失败最多自动尝试三次。Worker 租约过期后旧 attempt 标记为 `lease_expired`，新 Worker 从持久状态重新领取。
- 所有写命令要求 `Idempotency-Key`；任务控制同时使用 ETag 防止旧页面覆盖新状态。

## 5. 首条业务模板与 Skills 复用

固定模板包含：

1. 询盘结构化
2. 缺失信息收集
3. 产品匹配
4. 库存核对
5. 商务条件核对
6. 确定性报价计算
7. 报价草稿与产物
8. 内部审核
9. 客户确认/修改
10. 跟进计划

产品匹配、库存和报价计算复用现有确定性工具。缺资料或指定 SKU 不存在时进入客户待办，不自动选择替代产品。报价草稿在内部审核通过前保持内部可见；内部审核通过后才生成客户可下载的批准版本；客户确认后生成跟进计划，但 `automatic_send=false`。

Skills 的可复用内容包括输入要求、业务规则、输出契约、证据要求、模板和人工门禁。它们不提供任务租约、状态持久化、暂停令牌、Checkpoint、重规划或权限隔离。

## 6. 重规划与断点复用

补充要求先写入 `task_instruction`，随后任务产生 `task.replanning` 和新的 `task_plan_revision`。服务端依据字段映射确定最早受影响步骤，旧计划步骤和产物不删除。

| 修改内容 | 复用 | 重新执行/失效 |
|---|---|---|
| 收货地 | 询盘、缺失信息、产品匹配、库存 | 商务条件、报价计算、报价草稿、审核、客户确认、跟进 |
| 联系人 | 已完成业务步骤和现有客户确认待办 | 跟进计划 |
| SKU | 询盘、缺失信息 | 产品匹配、库存、商务条件、价格、报价、审核、客户确认、跟进 |

当变更影响内部审核时，旧批准报价立即撤销客户可见性并回到内部版本；旧 artifact 和旧 Checkpoint 保留审计，但失效 Checkpoint 不再用于恢复。

## 7. 对话绑定和实时协议

- 创建任务时持久化 `conversation_id + task_id + tenant_id + actor/account`。
- 前端选中任务只绑定当前对话，消息显式提交 `task_id`。
- 同一对话只有一个活动任务时，补充消息自动绑定该任务；存在多个活动任务且未指定时返回 `task.selection_required`，不让模型猜测。
- 绑定统一任务的聊天消息不会再进入旧 Agent 队列，避免相同外贸工具重复执行。
- WebSocket 推送 `task.snapshot` 和 `task.event`；刷新或重连先取权威快照，再通过 `after_sequence` 补拉事件。

## 8. 双端权限和数据隔离

工作空间接口位于 `/api/tasks/...`，仅注册在环回工作空间入口。客户接口位于 `/api/customer/tasks/...`，身份由服务端认证会话解析，不信任请求中的 account 字段。

客户投影使用白名单，仅返回客户可见的任务摘要、步骤状态、安全事件、客户待办和已批准 artifact 元数据。以下内容不会返回客户：内部步骤输出、库存明细、成本/内部计算、检查点、内部审核意见、文件系统路径和其他账号任务。跨 tenant、跨 account、伪造 conversation/task/artifact 统一返回 404。

## 9. 界面变化

- 工作空间外贸工作台以统一任务列表和任务详情替代新任务的旧活动权威视图，展示当前步骤、完成/待执行步骤、计划版本、检查点、产物、失败原因、状态和待人工事项。
- 对话区与工作台共享当前对话选中的任务，可执行暂停、恢复、取消、重试和补充要求。
- 客户门户提供中文、英文、德文状态、步骤和命令文案，只展示安全投影，并支持客户补资料和客户确认。
- 客户门户账号入口提供登录/注册切换；注册成功后自动登录并恢复账号级对话。客户密码使用 Argon2id，注册不会放宽 tenant/account/conversation 所有权过滤。
- 旧版活动仍以只读方式保留，没有强迁移缺少可靠对话、客户和计划归属的数据。

## 10. 验证结果

| 层级 | 结果 | 说明 |
|---|---|---|
| TaskRuntime 专项 | `14 passed` | 覆盖首条闭环、重规划、暂停/取消/重试、非法迁移、幂等未知结果、租约恢复、隔离、事件、artifact，以及等待输入后从阻塞步骤恢复 |
| 相关定向回归 | 已通过 | 会话、旧 Workflow、客户认证、旧工作台均包含在最终全量回归中，未出现回归失败 |
| 根目录全量回归 | `536 passed, 4 skipped, 1 warning, 40 subtests passed` | `python -m pytest test -q`，83.53 秒；包含客户门户注册、匿名发送、账号隔离和补充询盘字段后的断点恢复回归，warning 为既有 Starlette `httpx` TestClient 弃用提示 |
| Python 编译 | 通过 | TaskRuntime、双端 API/Channel、会话、入口和专项测试执行 `py_compile` |
| JavaScript 语法 | 通过 | `app.js`、`trade-workbench.js`、`customer-preview.js` 均通过 `node --check` |
| 客户注册真实 HTTP 冒烟 | 通过 | 本地 8766 注册返回 201、登录返回 200、认证会话为 true；专用冒烟账号随后清理 |
| 真实浏览器视觉 E2E | 未完成 | 应用内浏览器控制运行时初始化报错，未用静态字符串或独立 Playwright 冒充验收 |
| MySQL / 多 Worker / 长期运行 | 未完成 | 仅有迁移和适配器静态契约及 SQLite 租约恢复测试 |

应用内浏览器失败信息：

```text
failed to write kernel assets: 系统找不到指定的路径。 (os error 3)
```

## 11. 发布边界与后续门禁

`NANOCLAW_TASK_RUNTIME_ENABLED` 为统一运行时功能开关，默认启用；旧观察器和旧版活动暂不删除。以下项目完成前不得宣称生产就绪：

- 真实 MySQL 迁移、并发锁和多 Worker 争抢验收；
- 服务重启、长时间运行、任务堆积和备份恢复演练；
- 工作空间与客户门户真实浏览器中文/英文/德文、断线重连和移动端视觉 E2E；
- 生产认证、租户映射、HTTPS/反向代理和审计保留策略；
- 外部报价发布、邮件 Outbox/Receipt、结果未知人工复核和真实送达链路。

本阶段未发送邮件、未联系客户、未自动发布报价，也未删除旧活动数据。
