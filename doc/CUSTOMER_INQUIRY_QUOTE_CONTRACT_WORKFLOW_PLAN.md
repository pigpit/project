# 客户询盘、AI 报价、延迟审批恢复、合同签署与邮件闭环计划

> 制定日期：2026-07-28  
> 适用仓库：`E:\agent\nanoclaw`  
> 文档性质：实施计划，不代表功能已经完成  
> 当前结论：客户门户、工作空间和报价后台已有部分积木；结构化询盘、客户确认、跨端状态机、合同文件生成与授权下载尚未形成完整产品闭环。

## 1. 目标与范围

把当前以聊天消息为主的客户体验，升级为一条可追踪、可审核、可输出正式文件的外贸业务链：

1. 客户在独立客户门户填写结构化需求，而不是只能向聊天框描述。
2. 服务端调用本地大模型、企业知识库和业务数据库，完成字段整理、候选检索和报价草稿说明。
3. 金额、折扣、运费、库存、MOQ、汇率和有效期由确定性服务端代码计算，不交给大模型心算。
4. AI 报价草稿先进入工作空间，不向客户展示未经审批的金额；业务员可以稍后处理，流程持久停留在 `waiting_staff`。
5. 业务员审批后，流程从持久化检查点自动恢复，把已审批报价发布到客户门户。
6. 客户查看正式报价，可以接受或要求修改；接受必须绑定已审批的具体报价版本与哈希。
7. 客户接受后生成合同工作稿和 PDF 预览，工作空间对具体合同版本与文件哈希进行最终审批。
8. 最终审批和明确发送确认完成后，通过受控邮件 Outbox 把同一份已审批合同作为附件发送给已验证客户邮箱。
9. 客户门户和工作空间继续跟踪邮件与签署状态；未完成双方签署的文件必须显示“待签署”，不得宣称“已生效合同”。

### 1.1 首期不做

- 不自动加盖公司印章，不嵌入可复用的真实签章图片。
- 不自动代表客户或公司签名。
- 不接入真实电子签约平台；只预留后续接口。
- 不允许大模型直接审批、发布报价/合同、选择收件人或发送邮件。
- 不允许客户接口访问成本价、精确内部库存、内部备注、工作空间记忆或企业私有知识原文。
- 不把聊天记录本身当成报价单、审批记录或合同权威数据。

## 2. 当前实现与差距

| 能力 | 当前基础 | 本计划需要补齐 |
|---|---|---|
| 客户入口 | `customer.html`、客户登录、多对话、WebSocket 聊天和三语界面 | 结构化询盘向导、已审批报价卡、客户接受/修改、状态时间线、合同列表与下载 |
| AI 流程 | `Gateway`、客户 Agent、内部 Agent、Workflow 事件、MCP 工具 | 一个不依赖 Prompt 顺序的业务编排服务和后台任务恢复机制 |
| 询盘抽取 | RFQ v2、证据、`pending_confirmation`、确定性降级 | 绑定客户账号/租户、表单字段与对话补充的统一快照及版本 |
| 报价 | 产品查询、库存检查、确定性计算、报价版本 | 客户可见 DTO、业务员审批后发布、客户接受记录和修改后重新审批 |
| 审批 | `quotes`、`approval_records`、版本/内容哈希、工作空间邮件报价审批 UI | 长期等待与恢复、客户询盘统一审核队列、报价发布、合同终审 |
| 通知 | Workflow WebSocket、轮询补拉、邮件 outbox 模式 | 等待提醒、审批恢复事件、客户通知和可恢复 resume outbox |
| 文件/邮件 | 通用文本文件工具、知识库 PDF 读取、无附件的受控邮件正文投递 | 专用合同模型、DOCX/PDF、附件哈希、归档、授权下载与合同邮件投递 |

重点：现有 `agent/tools/filesystem.py` 是通用工作区文本读写工具，不是合同文件服务。合同生成不能直接开放成任意路径写文件工具。

## 3. 目标架构

```mermaid
flowchart LR
    Customer["客户"] --> Portal["客户门户 8766\n填写、确认、下载"]
    Portal --> CustomerAPI["客户专属 API\n身份与归属校验"]
    CustomerAPI --> TradeService["询盘报价状态机\n权威业务服务"]

    TradeService --> AI["本地大模型编排\n抽取、检索、起草"]
    AI --> RAG["企业知识检索\n仅返回受控候选"]
    TradeService --> Calc["确定性报价引擎\n价格、库存、运费、汇率"]
    TradeService --> DB["业务数据库\n版本、状态、审计"]

    Staff["内部业务人员"] --> Workspace["工作空间 8767\n审核、修改、发布"]
    Workspace --> OpsAPI["内部审核 API\n角色与 Origin 门禁"]
    OpsAPI --> TradeService

    TradeService --> Contract["合同文档服务\n模板、DOCX、PDF、哈希"]
    Contract --> Artifact["受控文件存储\n不可变版本"]
    Artifact --> CustomerAPI

    style Portal fill:#e2f1ff,stroke:#256aa8
    style AI fill:#dbeafe,stroke:#2563eb
    style Workspace fill:#fef3c7,stroke:#d97706
    style Contract fill:#dcfce7,stroke:#16a34a
```

### 3.1 三段职责

| 区域 | 可以做 | 不可以做 |
|---|---|---|
| 客户门户 | 填写、保存草稿、补充资料、查看并接受已审批报价、要求修改、下载已发布合同、查看签署状态 | 查看内部报价草稿、审批、改变权威价格、访问任意文件路径 |
| AI 中间层 | 结构化文本、检索候选、生成说明、识别风险、起草允许的大段描述性条款 | 决定价格、伪造缺失字段、审批、签章、发布、直接写任意文件 |
| 工作空间 | 查看待办时长、校验/审批报价、发布客户报价、查看合同预览、最终审批和确认邮件发送 | 自动超时批准、修改已审批版本后沿用旧审批、无痕替换合同文件 |

## 4. 端到端业务流程

```mermaid
sequenceDiagram
    actor C as 客户
    participant P as 客户门户
    participant S as 询盘报价服务
    participant M as 本地大模型
    participant B as 业务数据库/报价引擎
    participant W as 工作空间
    participant D as 合同文档服务

    C->>P: 填写公司、产品、数量、目的地和条款
    P->>S: 保存并提交询盘快照
    S->>M: 最小必要数据，抽取/检索/起草
    M-->>S: 字段候选、证据、风险和说明草稿
    S->>B: 查询产品/库存并确定性计算
    B-->>S: 报价计算快照与哈希
    S-->>W: 内部报价草稿 v1 + 持久化审核任务
    Note over S,W: 可等待数小时或数天；不占用内存协程，不自动批准
    W->>S: 审批或要求重算
    alt 报价数据过期、被修改或驳回
        S->>B: 重新校验并生成新版本
        B-->>W: 新审核任务
    else 报价审批通过
        S-->>P: 发布已审批正式报价 v1
        C->>P: 接受报价或要求修改
        P->>S: 客户决定 + 报价版本/哈希 + 幂等键
        alt 客户要求修改
            S->>M: 创建新处理轮次
            M-->>W: 新报价版本等待审批
        else 客户接受报价
            S->>D: 基于已接受报价生成合同预览
            D-->>W: DOCX 工作稿 + PDF 预览 + 文件哈希
            W->>S: 最终审批并明确确认发送
            S->>S: 原子写入恢复事件与邮件 Outbox
            S-->>P: 合同进入待签署，显示安全状态
            S-->>C: SMTP 发送已审批合同附件
        end
    end
```

## 5. 状态机设计

不要用一个模糊的 `processing` 覆盖所有阶段。询盘、报价、合同分别有状态，但由同一个业务聚合根校验合法迁移。

```mermaid
stateDiagram-v2
    [*] --> inquiry_draft
    inquiry_draft --> ai_processing: 客户提交
    ai_processing --> customer_action_required: 字段缺失或冲突
    customer_action_required --> ai_processing: 客户补充
    ai_processing --> pending_quote_approval: 内部报价草稿完成
    pending_quote_approval --> quote_revision_required: 驳回/数据过期
    quote_revision_required --> ai_processing: 重新处理
    pending_quote_approval --> quote_approved_pending_publication: 业务员审批具体版本与双哈希
    quote_approved_pending_publication --> approved_quote_issued: Worker 按审批记录恢复并发布
    approved_quote_issued --> customer_quote_revision_requested: 客户要求修改
    customer_quote_revision_requested --> ai_processing
    approved_quote_issued --> quote_accepted: 客户接受指定版本
    quote_accepted --> contract_preview_ready: 生成合同预览
    contract_preview_ready --> contract_revision_required: 最终审核驳回
    contract_revision_required --> contract_preview_ready: 生成新合同版本
    contract_preview_ready --> pending_contract_approval: 等待最终审批
    pending_contract_approval --> contract_approved_waiting_email: 终审具体版本与文件哈希
    contract_approved_waiting_email --> email_queued: 独立确认收件人和附件后排队
    email_queued --> email_sending: Worker 领取
    email_sending --> issued_unsigned: SMTP 接受同一合同附件
    email_sending --> email_retry_wait: 可安全重试失败
    email_sending --> email_outcome_unknown: 结果未知，人工核查
    email_retry_wait --> email_sending
    issued_unsigned --> signed_copy_received: 上传或接收线下签署件
    signed_copy_received --> signature_confirmed: 有权人员确认签署件
    signature_confirmed --> effective: 独立确认生效条件满足
```

### 5.1 关键迁移规则

- `pending_confirmation` 字段存在时，不得生成可提交的报价草稿。
- 未经业务员审批的报价草稿不得向客户返回金额或下载文件。
- `pending_quote_approval` 可以长期等待；到期只提醒/升级，不自动批准、不自动发布。
- 审批发生时必须重新校验当前报价版本、内容/计算哈希、库存/运费/汇率有效期；陈旧结果进入 `quote_revision_required`。
- 审批与恢复任务在同一事务中写入，恢复 Worker 根据幂等键继续流程；重复审批或重复消费不能重复发布报价。
- 客户接受必须绑定 `quote_id + approved_quote_version + content_hash + calculation_hash`。
- 客户要求修改后必须创建新报价版本并重新经过业务审批，旧接受记录不能沿用。
- 合同预览必须绑定客户已接受的报价版本和模板版本。
- 终审必须绑定 `contract_version + artifact_sha256`；重新渲染也视为新合同版本。
- “批准并发送”只能排入已审批合同原始文件字节，不能现场重新生成或让模型选择收件人。
- `outcome_unknown` 不得自动重发；必须先人工核查，避免客户收到重复合同。
- `issued_unsigned` 只表示正式发布、等待签署；只有满足签署规则后才能进入 `effective`。

## 6. 客户门户改造计划

### 6.1 页面结构

在现有三段式客户门户中增加“询盘单据视图”，聊天保留为补充说明渠道：

1. `我的询盘`：显示询盘号、客户动作、审核状态、合同状态和更新时间。
2. `填写需求`：分步向导，支持保存草稿和返回修改。
3. `正式报价`：只有业务员审批后才显示结构化报价卡，不只显示 Markdown 消息。
4. `审核进度`：显示客户可见的安全状态，不暴露内部意见和技术错误。
5. `合同与签署`：列出当前账号有权访问的合同、邮件状态和签署状态。
6. `补充沟通`：沿用当前对话，所有消息绑定 `inquiry_id`，但不自动改变权威字段。

### 6.2 首期客户填写字段

| 分组 | 字段 | 规则 |
|---|---|---|
| 客户主体 | 联系人、公司、邮箱、国家/地区、账单地址 | 登录账号提供的邮箱不能由请求体冒充其他账号 |
| 商品明细 | 产品、规格、数量、单位、客户料号、备注 | 多行；数量必须大于 0；产品匹配不唯一时要求确认 |
| 交付 | 目的地、Incoterm、指定地点、期望交期 | Incoterm 与 named place 分开保存 |
| 商务 | 币种、付款偏好、是否需要样品 | 只是客户偏好，不直接覆盖业务规则 |
| 附件 | 规格书、图片等 | 首期可后置；需要独立安全上传、扫描和大小限制 |

### 6.3 客户动作

- `save_draft`：只保存当前客户自己的询盘草稿。
- `submit_for_quote`：冻结询盘输入版本并启动 AI 处理；内部报价草稿自动进入业务审核队列。
- `request_quote_revision`：对已审批报价提交结构化修改意见，生成新处理轮次和新审批任务。
- `accept_approved_quote`：接受指定已审批报价版本，触发合同准备流程。
- `download_contract`：下载已发布且属于当前账号的合同 PDF。

客户按钮文案使用“接受报价并准备合同”，不使用“批准报价”；报价仍必须先由业务员审批。

## 7. 大模型中间层计划

### 7.1 大模型负责

- 将客户表单、聊天补充和附件摘要整理成 RFQ v2 候选。
- 为每个抽取字段提供证据、置信状态和冲突说明。
- 生成产品检索词并解释候选差异。
- 从批准可用的企业知识中生成带引用的产品/交付说明草稿。
- 起草合同中允许由模型辅助的描述性条款，例如包装说明草稿或特殊要求摘要。
- 对缺失、冲突、异常数量和条款风险提出问题。

### 7.2 大模型不负责

- 不计算或修改价格、折扣、运费、税费、汇率和总额。
- 不把模糊字段猜成已确认字段。
- 不查询或返回客户无权看到的企业私有数据。
- 不执行审批、发布、签章、邮件发送和文件路径选择。
- 不直接输出最终 DOCX/PDF；它只返回符合 JSON Schema 的受限字段或文本片段。

### 7.3 编排方式

新增服务端 `TradeCaseOrchestrator`，由状态机决定下一步，而不是让 Agent 自由决定流程顺序。每个处理轮次保存：

- 输入快照哈希、模型/提示版本和语言；
- 工具调用摘要和安全错误码；
- RFQ 字段证据和缺失项；
- 产品候选与选中理由；
- 报价计算输入、输出、计算器版本和哈希；
- 生成的客户可见说明草稿；
- 开始、完成、失败、重试和取消状态。

失败后可以安全重试；重启后未完成任务可以恢复；同一个输入版本和幂等键不得重复创建报价。

## 8. 工作空间改造计划

### 8.1 新增“客户询盘审核”工作台

在当前工作空间增加独立导航和审核队列，不把客户任务混进普通聊天消息：

- 待补充：AI 或客户仍有缺失字段；
- 待报价审核：AI 内部报价草稿已经完成，显示等待时长、提醒状态和数据有效期；
- 待客户决定：正式报价已发布，等待客户接受或要求修改；
- 待合同终审：客户已接受报价，合同预览已生成；
- 待邮件发送/结果未知：已确认发送或需要人工核查 SMTP 结果；
- 待签署/已签署：合同已发送后的签署进度；
- 已驳回/已关闭：保留原因和审计记录。

### 8.2 审核详情

- 原始客户填写与后续补充；
- AI 抽取字段、逐字段证据、缺失项和风险；
- 产品候选、库存/MOQ 检查和数据时间；
- 确定性计算明细、汇率/运费快照和计算哈希；
- 报价版本差异、业务员审批版本及客户接受的具体版本；
- 合同模板版本、合同预览、文件哈希和校验结果；
- 通过、驳回、要求修改和发布动作的影响说明。

### 8.3 审批动作

- `request_customer_changes`：在报价审批前退回客户补充。
- `revise_quote`：生成新报价版本并重新进入报价审批。
- `approve_quote`：审批当前报价版本和双哈希并触发持久化恢复任务；后续由 Worker 按审批记录发布正式报价。
- `generate_contract_preview`：从客户已接受的报价生成合同工作稿和 PDF 预览。
- `approve_contract`：审批具体合同版本和文件哈希。
- `reject_contract`：记录原因并使该版本不可发布。
- `queue_contract_email`：作为合同审批之后的独立人工动作，二次确认收件人后只把已审批的相同文件字节排入邮件 Outbox。

内部写操作需要可信操作者、角色检查、CSRF/Origin 门禁、`Idempotency-Key` 和 `If-Match`。客户会话凭据不能调用这些接口。

### 8.4 长时间等待与审批后恢复

- 审核任务是数据库中的持久状态，不使用 `await reviewer_click()` 一类只存在于进程内的等待。
- `waiting_staff` 可以保持数小时或数天；服务重启、浏览器关闭和 WebSocket 断线都不能丢失任务。
- 工作空间显示 `waiting_since`、等待时长、报价有效截止、提醒次数和是否超出 SLA；提醒只通知，不改变审批状态。
- 审批接口使用 `If-Match`、版本/哈希校验和 `Idempotency-Key`。审批成功时，在同一事务中写审批决定、流程事件和 `workflow_resume_outbox`。
- 恢复 Worker 使用租约领取 outbox，重新校验报价仍是当前版本且业务快照仍有效，然后发布客户报价；失败可安全重试。
- 如果库存、汇率、运费或报价有效期在等待期间失效，流程回到重算/重新审批，而不是把陈旧价格发给客户。
- 重复点击审批、Worker 崩溃后重领和多实例竞争均不得重复发布报价或重复排入合同邮件。

## 9. 合同文件输出能力

### 9.1 合同权威数据模型

合同不是让模型自由生成的一篇文章，而是“确定性字段 + 受控条款 + 模板版本”的渲染结果。

| 内容 | 权威来源 |
|---|---|
| 合同编号 | 服务端编号规则 |
| 卖方主体、地址、收款信息 | 受控公司主数据 |
| 买方主体、地址、联系人 | 客户确认资料 |
| 商品、SKU、规格、数量 | 客户已接受的已审批报价版本 |
| 单价、总额、币种 | 客户已接受的确定性报价计算快照 |
| Incoterm、地点、交期、付款 | 客户已接受的已审批报价或人工确认字段 |
| 标准法律条款 | 已批准合同模板 |
| 特殊要求描述 | 模型草稿，经字段白名单和人工审核 |
| 签章/签名 | 人工或未来电子签约系统，首期不自动生成 |

### 9.2 输出格式

- 内部：`DOCX` 工作稿，允许受控下载和人工复核。
- 审核：`PDF` 预览，工作空间终审绑定该文件 SHA-256。
- 客户：终审后发布同一份 `PDF`；默认不提供可编辑 DOCX。
- 元数据：保存合同 JSON 快照、模板版本、渲染器版本、文件大小、MIME、页数和 SHA-256。

建议文件名：`Contract_{contract_number}_v{version}.pdf`。实际存储使用服务端生成的不可猜测 ID，不信任客户提供的文件名。

### 9.3 渲染流水线

```mermaid
flowchart LR
    Snapshot["已确认合同 JSON 快照"] --> Validate["Schema 与业务规则校验"]
    Template["批准的模板版本"] --> Merge["受控字段合并"]
    Validate --> Merge
    Merge --> DOCX["生成 DOCX 工作稿"]
    Merge --> PDF["生成 PDF 预览"]
    DOCX --> QA["格式与内容校验"]
    PDF --> QA
    QA --> Hash["计算 SHA-256 与元数据"]
    Hash --> Review["工作空间终审"]
    Review --> Publish["发布原始已审批 PDF 字节"]
```

实现前先做渲染器技术验证，要求：中文/英文/德文、商品表格、分页、页眉页脚、页码、金额格式、长公司名、无网络运行和容器/Windows 一致性。选择并锁定依赖版本后再进入正式实现；不得默认系统已安装 Word 或 LibreOffice。

### 9.4 文件存储与下载

建议内部逻辑结构：

```text
workspace/contracts/
└─ {tenant_id_hash}/
   └─ {contract_id}/
      ├─ manifest.json
      ├─ v1/
      │  ├─ contract.docx
      │  └─ contract.pdf
      └─ v2/
         ├─ contract.docx
         └─ contract.pdf
```

- API 永远只接受 `contract_id` 和 `version`，不接受磁盘路径。
- 下载前服务端校验租户、账号、发布状态和文件哈希。
- 响应使用固定 MIME、`Content-Disposition`、`nosniff`、私有缓存策略和审计事件。
- manifest 与文件采用临时文件、校验后原子替换；失败不留下半成品为可下载状态。
- 数据库保存相对对象键，不向浏览器返回绝对路径。
- 合同保留期、删除、法律留存和备份恢复需由业务/法务另行确认。

### 9.5 通过邮箱发送合同

现有 `EmailDeliveryRepository` 已有报价审批、版本/内容哈希、收件人 allowlist、幂等键、Worker 租约、失败重试、dead letter 和 `outcome_unknown`，可以复用可靠投递骨架；但当前快照只有 `subject_snapshot` 和 `body_snapshot`，没有合同附件，必须扩展而不能假设已经支持。

合同邮件队列至少绑定：

- `contract_id + contract_version + artifact_id + artifact_sha256`；
- 客户已接受的 `quote_id + quote_version + content_hash + calculation_hash`；
- 合同最终审批记录和审批哈希；
- 受控发件账号、已验证客户邮箱、主题/正文快照；
- 附件文件名、MIME、大小和 SHA-256；
- 幂等键、尝试次数、租约、SMTP Message-ID 和审计事件。

收件人默认来自当前认证客户账号的已验证邮箱。更换收件人必须由客户重新验证或由有权业务员显式确认，不能让模型从聊天文本中提取后直接发送。

邮件状态沿用并扩展现有语义：`pending -> sending -> accepted / retry_wait / dead_letter / stale / outcome_unknown`。`accepted` 只表示 SMTP 服务器接受，不等于客户实际收到；如需证明送达，后续接入 DSN、退信处理或受控收件验证。超时进入 `outcome_unknown`，不得自动重发同一合同。

客户接受报价不会绕过合同最终审批。首期采用工作空间显式动作“批准合同并发送”：业务员检查精确收件人和附件哈希后确认，服务端才把不可变附件排入 Outbox；Agent/LLM 没有 SMTP 工具。

## 10. 数据模型改造

优先扩展现有 RFQ、报价、审批 Repository，不新建一套与邮件报价互不兼容的平行核心。邮件专属 `ops_email_quote_workflow` 只作为来源适配，不作为客户门户的核心模型。

| 实体 | 关键字段 |
|---|---|
| `trade_case` | `case_id`、`tenant_id`、`customer_account_id`、`conversation_id`、`status`、`version` |
| `rfq_request` | 来源、输入版本、原始表单快照、RFQ v2、缺失字段、证据哈希 |
| `ai_work_run` | 输入哈希、模型/提示版本、状态、错误码、开始/完成时间 |
| `quote` | 当前版本、状态、客户/询盘关联 |
| `quote_version` | 不可变报价内容、计算快照、`content_hash`、`calculation_hash` |
| `customer_decision` | 接受/要求修改、已审批报价版本、哈希、账号、时间、幂等键、意见 |
| `review_task` | 报价/合同类型、目标版本、`waiting_since`、SLA、提醒、状态、分配人、决定和意见 |
| `workflow_resume_outbox` | 审批事件、恢复步骤、幂等键、租约、尝试次数、下次执行时间和错误码 |
| `quote_publication` | 已审批报价版本、客户可见快照、发布时间和发布幂等键 |
| `contract` | 合同编号、关联已接受报价、当前版本、邮件/签署/生效状态 |
| `contract_version` | 模板版本、权威 JSON、报价哈希、文件哈希、渲染器版本、状态 |
| `artifact` | 对象键、MIME、大小、SHA-256、可见范围、创建时间 |
| `email_delivery_attachment` | 投递 ID、artifact ID、合同版本、文件名、MIME、大小、附件 SHA-256 |
| `notification_outbox` | 事件类型、目标、去重键、投递状态和重试次数 |
| `audit_event` | 操作者、动作、对象、版本、结果、安全元数据 |

所有权过滤必须在 Repository 查询中强制执行，不能依赖前端隐藏按钮。

## 11. 真实处理进度与双端可观测性

当前客户门户的 `showWorkflow('processing')` / `showWorkflow('done')` 只根据前端发送消息和收到最终回复切换，属于粗粒度 UI 提示，不是大模型真实处理进度。本计划必须替换这套逻辑，禁止用计时器、轮播动画或假百分比模拟业务推进。

### 11.1 权威进度来源

每个客户询盘每次处理都创建独立 `process_run`，后端在真实动作发生时追加 `process_event`：

| 实体 | 关键字段 |
|---|---|
| `process_run` | `run_id`、`case_id`、`tenant_id`、`customer_account_id`、`input_version`、`status`、`current_step`、`last_sequence`、开始/结束时间 |
| `process_event` | `run_id`、单调递增 `sequence`、`step`、`event_type`、`status`、发生时间、耗时、安全数据、内部错误码 |

`process_event` 使用 append-only（只追加、不原地改历史）记录。`process_run` 是便于查询的当前快照，可以由事件重建。每个节点只有在真实代码开始、完成、等待或失败时才能发出对应事件。

### 11.2 真实节点

```mermaid
flowchart LR
    A["校验询盘"] --> B["大模型整理字段"]
    B --> C["匹配产品"]
    C --> D["检索知识"]
    D --> E["检查库存/MOQ"]
    E --> F["确定性计算报价"]
    F --> G["生成内部报价草稿"]
    G --> H["等待业务员审批"]
    H --> I["发布正式报价"]
    I --> J["等待客户接受"]
    J --> K["生成并校验合同"]
    K --> L["最终审批并发送邮件"]
```

节点状态限定为：`queued`、`running`、`waiting_customer`、`waiting_staff`、`completed`、`failed`、`cancelled`。进度条按已完成的权威节点和当前节点派生，不由前端随时间增长；无法准确估算时显示节点和已耗时，不显示虚假“87%”。

### 11.3 工作空间视图

工作空间新增“客户处理进程”总览，内部有权人员可以看到每一个客户业务单的：

- 脱敏客户标识、询盘号、当前处理轮次和输入版本；
- 当前真实节点、状态、开始时间、已耗时和最后事件时间；
- `waiting_staff` 等待时长、SLA、提醒次数和报价数据是否仍有效；
- 正在使用的模型/流程版本、重试次数和安全错误码；
- 当前由谁等待：系统、客户还是业务人员；
- 报价、客户确认、合同和审批状态；
- 点击后查看完整内部事件时间线，但不在普通日志里展示客户原文或密钥。

列表支持按租户、客户、状态、当前节点、等待方和更新时间筛选，并使用分页；不能把所有客户详情一次性推到每个浏览器。内部权限至少区分 `trade_viewer`、`trade_reviewer`、`contract_approver`。

### 11.4 客户门户视图

客户门户只展示当前账号自己的询盘进度，并通过“客户可见投影”把内部节点转换为安全文案：

| 内部真实节点 | 客户可见文案示例 | 客户可见信息边界 |
|---|---|---|
| `rfq_extracting` | 正在整理您的需求 | 不显示模型提示、内部证据路径 |
| `product_matching` / `knowledge_retrieving` | 正在匹配产品资料 | 不显示内部 SKU 成本、私有文档名 |
| `inventory_checking` / `quote_calculating` | 正在核对供货与报价条件 | 不显示成本价和精确内部库存 |
| `waiting_customer` | 需要您补充或确认信息 | 只显示允许公开的缺失字段 |
| `waiting_staff` | 业务团队正在审核报价 | 不显示审核人、内部意见或虚假完成时间 |
| `approved_quote_issued` | 正式报价已准备，请查看并确认 | 只显示已审批客户报价快照 |
| `contract_rendering` | 正在准备合同文件 | 不显示存储路径和模板内部信息 |
| `email_queued` / `email_sending` | 合同邮件正在发送 | 只显示脱敏邮箱和安全状态 |
| `issued_unsigned` | 合同已发送，等待签署 | 提供授权下载入口和脱敏邮件记录 |

客户不能通过修改 `case_id`、`run_id`、WebSocket 订阅参数或游标看到其他客户的任何运行是否存在；越权查询统一返回 404。

### 11.5 实时与恢复机制

- WebSocket 推送 `process.snapshot` 和 `process.event`，携带 `case_id`、`run_id` 和 `sequence`。
- 浏览器按 `sequence` 去重和补序，不用收到事件的本地时间猜顺序。
- 首次打开、刷新、断线重连后先通过 REST 获取权威 snapshot，再请求 `after_sequence` 之后的事件。
- 每 3-5 秒轮询只作为 WebSocket 丢失事件的补偿，不是权威进度生成器。
- 服务重启后从持久化 Repository 恢复 `running`/`queued` 任务；无法确认是否完成的外部动作进入安全失败或人工复核，不伪装成功。
- `waiting_staff` 不需要 Worker 持有租约；审批后才产生可领取的 resume outbox。等待多久都不能消耗运行线程或在重启后丢失。
- 同一客户可以有多个询盘和历史处理轮次；事件按 `case_id + run_id` 隔离，迟到事件不能更新另一个询盘。

现有 `WorkflowService` 的事件模型和 sequence 可以复用思路，但当前 JSON 文件、`owner_id=local` 和内部 Web 对话绑定不足以支撑全客户、多进程和客户安全投影。M1 需要将其演进为数据库持久 Repository，或建立新的统一 process-run 服务并让旧工作流适配接入。

## 12. API 契约草案

### 12.1 客户门户 API

| 方法 | 路径 | 作用 |
|---|---|---|
| `POST` | `/api/customer/inquiries` | 创建询盘草稿 |
| `GET` | `/api/customer/inquiries` | 列出当前账号的询盘 |
| `GET` | `/api/customer/inquiries/{id}` | 获取客户可见询盘聚合 |
| `PATCH` | `/api/customer/inquiries/{id}` | 更新草稿，要求版本匹配 |
| `POST` | `/api/customer/inquiries/{id}/submit` | 冻结输入并启动 AI 草稿任务 |
| `POST` | `/api/customer/quotes/{id}/decisions` | 接受已审批报价或要求修改；拒绝内部草稿/旧版本 |
| `GET` | `/api/customer/inquiries/{id}/progress` | 获取当前账号询盘的真实进度快照 |
| `GET` | `/api/customer/process-runs/{id}/events` | 按 sequence 补拉客户安全事件 |
| `GET` | `/api/customer/contracts` | 列出当前账号已发布合同 |
| `GET` | `/api/customer/contracts/{id}` | 查看合同、脱敏邮件和签署状态 |
| `GET` | `/api/customer/contracts/{id}/download` | 授权下载发布态 PDF |

### 12.2 工作空间 API

| 方法 | 路径 | 作用 |
|---|---|---|
| `GET` | `/api/ops/trade-cases` | 按状态筛选客户业务单 |
| `GET` | `/api/ops/trade-cases/{id}` | 获取内部审核详情 |
| `GET` | `/api/ops/process-runs` | 分页查看所有有权客户的真实处理进程 |
| `GET` | `/api/ops/process-runs/{id}/events` | 查看内部事件时间线 |
| `POST` | `/api/ops/quotes/{id}/revisions` | 创建不可变报价新版本 |
| `POST` | `/api/ops/quotes/{id}/approval-decisions` | 审批、驳回或要求修改当前报价；审批时写入流程恢复 Outbox |
| `POST` | `/api/ops/contracts` | 生成合同预览版本 |
| `GET` | `/api/ops/contracts/{id}/preview` | 查看受保护预览 |
| `POST` | `/api/ops/contracts/{id}/approval-decisions` | 终审或驳回指定版本与文件哈希 |
| `POST` | `/api/ops/contracts/{id}/email-commands` | 在合同已审批后独立确认收件人并排入同一附件 |
| `GET` | `/api/ops/contract-deliveries` | 查询合同邮件投递和异常状态 |

所有写接口返回稳定错误码，例如：`version_conflict`、`pending_fields`、`quote_not_approved`、`quote_snapshot_expired`、`customer_acceptance_stale`、`contract_hash_mismatch`、`approval_stale`、`artifact_not_ready`、`contract_recipient_unverified`、`email_outcome_unknown`、`forbidden_transition`。

## 13. 预计代码影响范围

| 区域 | 预计新增/修改 |
|---|---|
| 客户页面 | `channels/web_ui/customer.html`、`static/customer-preview.js`、`static/css/customer.css`；后续建议拆出 `customer-inquiry.js`、`customer-contracts.js` |
| 客户 API | `channels/customer_portal.py`；新增 `channels/customer_trade_api.py` |
| 工作空间页面 | `channels/web_ui/index.html`、`static/app.js`、`static/app.css`；后续建议拆出 `ops-trade-review.js` |
| 工作空间 API | `channels/web.py`；新增 `channels/trade_ops_api.py` |
| 业务服务 | 新增 `agent/business/trade_case_service.py`、`trade_orchestrator.py`、`process_run_service.py`、`workflow_resume_worker.py`、`contract_service.py`、Repository 接口 |
| 数据模型 | `agent/models/schemas.py`、SQLite/MySQL migration、`sqlite_database.py`、`mysql_database.py` |
| AI/MCP | 扩展 RFQ/产品/报价工具的结构化契约；不把审批/发布能力交给客户 Agent |
| 文档渲染 | 新增 `agent/documents/` 或 `agent/business/contracts/`，包含模板、渲染器、验证器和 artifact store |
| 合同邮件 | 扩展 `email_delivery_repository.py`、`email_delivery_service.py`、SMTP sender 和迁移，增加合同附件与 artifact/hash 门禁 |
| 测试 | 客户 API、状态机、跨账号 ACL、报价属性、审批陈旧版本、DOCX/PDF 快照、下载授权、浏览器双端 E2E |

新增模块名在 M0 契约评审后冻结，避免边实现边改边界。

## 14. 分阶段实施路线

| 阶段 | 目标 | 主要交付 | 完成标准 | 当前状态 |
|---|---|---|---|---|
| M0 | 冻结业务契约 | 状态机、JSON Schema、API、角色、报价审批/合同发送双人工门禁、合同模板字段表 | 非法迁移、字段来源、长期等待和审批边界全部可测试 | 已完成（仅契约层，2026-07-28） |
| M1 | 统一持久化与恢复核心 | `trade_case`、process run/event、review task、resume outbox、客户决定、合同/artifact Repository 与迁移 | 等待跨重启保留；审批后幂等恢复；跨账号查询返回 404 | 未开始 |
| M2 | 客户结构化填写 | 询盘向导、草稿保存/恢复、客户专属 API、三语和响应式 | 客户可完成多商品询盘；刷新恢复；360px 可用；无内部字段泄露 | 未开始 |
| M3 | AI 受控编排与内部报价草稿 | 异步 orchestrator、真实节点事件、RFQ v2、RAG 候选、确定性报价、创建审核任务 | 未审批金额不向客户展示；缺失项阻断；金额 oracle/属性测试通过 | 未开始 |
| M4 | 工作空间报价审核与恢复 | 全客户进程、等待时长/SLA、报价审核、快照再校验、resume Worker、客户报价发布 | 可等待多日和跨重启；审批后自动恢复一次；过期报价重新审批 | 未开始 |
| M5 | 客户正式报价与接受 | 已审批报价卡、接受/修改、版本/hash 绑定、新版本重新审批 | 客户只能接受已审批当前版本；旧版本/重复请求安全冲突或幂等 | 未开始 |
| M6 | 合同文件流水线 | 合同 Schema、批准模板、DOCX/PDF、视觉校验、artifact manifest/hash | 中英德/表格/分页通过；相同输入可追踪；失败无半成品 | 未开始 |
| M7 | 合同终审与受控邮件 | 合同预览、hash 终审、附件 outbox、租约/重试/结果未知、客户合同页 | 只发送已审批原字节到已验证邮箱；`outcome_unknown` 不自动重发 | 未开始 |
| M8 | 签署状态与生产门禁 | 手工上传签署版或电子签约接口占位、退信/送达、保留/备份/监控/安全验收 | `accepted` 不误报送达，`issued_unsigned` 不误报生效；运行手册通过评审 | 未开始 |

推荐顺序严格按 M0 → M1 → M2/M3 → M4 → M5 → M6 → M7 → M8。M2 页面壳和 M3 服务内部可以并行开发，但 M4 前必须完成 M1 的所有权、版本和幂等契约。

## 15. 验收矩阵

### 15.1 客户门户

- 客户能填写多商品询盘、保存、刷新恢复和继续编辑。
- AI 缺失/冲突字段以表单问题返回，不静默猜测。
- 未审批报价金额不会出现在客户 API、WebSocket、页面或下载文件中。
- 业务员审批后才显示正式报价，包含已审批版本、数据时间和有效期。
- 客户接受绑定具体已审批版本和哈希；旧页面或重复点击不会生成重复合同。
- 客户 A 不能读取客户 B 的询盘、报价、状态或合同，统一安全返回 404。
- 已发布合同可下载；未发布、已撤回或不属于当前账号的合同不可下载。
- 进度来自后端真实节点事件；刷新和断线后恢复；不会随着时间自行增长。
- 客户只能看到自己的业务单和安全投影，不暴露内部工具名、私有数据和错误详情。

### 15.2 AI 与报价

- RFQ 每个关键字段都有来源状态；无证据字段保持 `pending_confirmation`。
- SKU 匹配不唯一、低于 MOQ、库存不足或运费缺失时阻断。
- 金额由独立 oracle/属性测试验证，模型输出不能覆盖计算结果。
- RAG 只影响候选和说明，不成为价格、库存、审批或合同状态的权威来源。
- 任务失败、重试、重启和重复请求不会生成多份报价或丢失状态。
- AI 完成内部草稿后停止在 `waiting_staff`，不因等待超时自行向客户发布。

### 15.3 工作空间审批

- 审核员能看到客户输入、证据、计算快照、风险和版本差异。
- 审核任务等待数小时/数天和服务重启后仍存在；提醒和 SLA 超时不会改变审批状态。
- 审批前重新校验库存、汇率、运费、有效期、版本和哈希；陈旧报价回到重算/重新审批。
- 审批只能作用于当前不可变版本；内容或计算哈希变化后旧审批失效。
- Agent、客户凭据和普通只读操作者无法审批或发布。
- 驳回、要求修改、批准和发布都产生不可篡改的审计事件。
- 有权人员能分页查看每个客户每个询盘的真实处理轮次、当前节点、等待方、耗时和事件时间线。
- 服务重启后进行中的任务恢复或明确失败，不把未知结果显示为完成。
- 审批事务提交后，恢复 Worker 即使崩溃重启也只向客户发布一次正式报价。

### 15.4 合同文件

- 合同编号、双方主体、商品、金额、币种、交付和付款字段与权威 JSON 一致。
- DOCX/PDF 支持中文、英文、德文、长文本、多商品表格、分页、页眉页脚和页码。
- PDF 预览和最终发布文件 SHA-256 相同；重新渲染必须生成新版本并重新审批。
- 文件名、MIME、大小、页数、模板/渲染器版本和哈希可追踪。
- 下载接口不接受路径，不泄露磁盘位置，阻断路径穿越和 ID 枚举。
- 未签署文件清楚标记“待签署”；没有签章能力时不显示“已生效”。
- 合同邮件附件与最终审批的 artifact SHA-256 完全一致；正文、收件人和附件快照可追踪。
- SMTP `accepted`、实际送达、客户签署和合同生效是四个不同状态；超时结果未知时不自动重发。

### 15.5 双端浏览器验收

- 客户门户和工作空间分别在桌面、900px、680px、390px 验证。
- 中文、英文、德文的表单、状态、错误、按钮、合同元数据同步切换。
- 客户提交后，工作空间能看到新任务；审批后，客户无需重新登录即可看到安全状态更新。
- 人为等待审批并重启服务后，工作空间仍显示同一任务；审批后双端从持久化 sequence 继续，而不是重新跑完整流程。
- 断线重连和轮询补拉不会串询盘、串客户或重复提示。
- 人为延迟或阻断某个真实节点时，双端停留在该节点；解除后才由后端事件推进。

## 16. 安全、法律与运维门禁

- 客户数据始终按 `tenant_id + customer_account_id` 服务端过滤。
- 传给模型的数据遵循最小必要原则；是否允许外部模型处理合同内容必须由配置显式批准。本地模型仍需记录模型和提示版本。
- 合同模板只能由受信任管理员发布；模板上传和变更需要审批、病毒/宏检查和版本留存。
- DOCX 禁止宏；PDF 禁止外链和动态脚本；文件内容和元数据做隐私扫描。
- 公司主体、银行账户、税号、签字人和标准条款必须来自受控主数据，不从客户输入或模型自由文本获取。
- 合同邮件收件人必须来自已验证客户邮箱或有权人员显式确认；客户文本和模型输出不能直接指定收件人。
- 真实签章、电子签名、法律生效条件、合同保留期和跨境数据规则必须由法务/业务负责人确认。
- 本地技术验收与生产批准分开报告。测试通过不代表模板获法务批准、签章有效或生产备份/并发已验收。

## 17. 实施前需要业务方确认的决策

这些决策不会阻塞 M0/M1 技术骨架，但必须在 M6 合同模板实现前确定：

1. 首期合同是中英双语、纯英文，还是按客户语言生成中/英/德版本。
2. 合同主体、编号规则、币种、税费、银行信息和标准条款的权威来源。
3. “正式合同”在业务上的含义：公司发布待签署文件，还是必须完成双方签署才算正式。
4. 首期是否只下载 PDF；内部 DOCX 是否允许业务员下载修改，以及修改后如何重新导入并重新审批。
5. 哪些字段变化必须要求客户重新确认；本计划给出的重大商业字段清单作为默认基线。
6. 审批角色是一人终审，还是业务审核 + 财务/法务二级审批。
7. 合同文件和审计记录的保留期、撤回规则、备份和删除授权。
8. 合同邮件是“合同最终审批后由同一按钮确认发送”，还是由另一名人员执行独立发送确认；默认采用同一页面二次确认但保留独立审计动作。

在这些决策未确认前，系统采用最保守默认值：中英字段能力、PDF 客户下载、内部 DOCX 工作稿、单一可信终审角色、无自动签章、发布后状态为 `issued_unsigned`。

## 18. 第一批实施任务卡

### 任务卡 A：M0 契约冻结（已完成，仅契约层）

- 输出 `trade_case`、客户决定、合同快照的 JSON Schema。
- 输出状态迁移表和稳定错误码。
- 冻结报价审批与合同发送两个人工门禁、角色矩阵、客户/内部 DTO 白名单。
- 为非法迁移、长期等待、陈旧版本、跨账号、无权限审批和重复恢复编写合同测试。

实施记录（2026-07-28）：新增 `agent/business/trade_case_contracts.py`、`doc/schema/*_v1.schema.json` 和 `test/test_customer_trade_m0_contracts.py`，冻结 `trade-case.v1` 状态、角色、路由、哈希、DTO 与错误码契约；M0 定向合同测试 `86 passed`。本阶段没有创建数据库表、注册 API、修改页面、启动 Worker、生成合同文件或发送邮件，M1–M8 仍未开始。

### 任务卡 B：M1 Repository 与迁移

- 在 SQLite 建立本地开发迁移和 Repository。
- 为 MySQL 建立同构迁移与协议边界，不默认切换生产后端。
- 实现版本、哈希、幂等、outbox 和审计事务。
- 实现 process run/event 的单调 sequence、快照重建、客户安全投影和断线补拉。
- 实现 `workflow_resume_outbox`、租约领取、过期快照再校验和审批后幂等恢复。
- 保持现有默认后端不变，迁移失败时失败关闭。

### 任务卡 C：M2 客户询盘向导

- 在客户门户增加结构化表单和草稿恢复。
- 接入客户专属 API 和服务端所有权过滤。
- 保留聊天作为补充说明，并绑定业务单 ID。
- 完成三语、无障碍和响应式浏览器验收。

完成 A、B、C 后，才进入 AI 草稿、工作空间审核和合同文件生成实现。
