<!-- ppt-master-schema: design-spec/v1 -->
# NanoClaw 产品介绍 - Design Spec

## I. Project Information

| Item | Value |
| --- | --- |
| Project Name | NanoClaw 产品介绍 |
| Canvas Format | PPT 16:9 (1280×720) |
| Page Count | 11 |
| Target Audience | 潜在客户、合作伙伴和技术评估者 |
| Communication Intent | 先让受众理解外贸协作中的信息断裂与自动化越界，再说明 NanoClaw 的受控工作流、技术边界、当前完成情况和下一步试点方向 |
| Desired Audience Outcome | 受众能够判断 NanoClaw 是否适合自己的询盘、知识检索或邮件审核场景，并知道哪些能力已在本地完成、哪些仍需补充验证 |
| Core Message / Ask / Action | NanoClaw 让 AI 做整理与检索，让团队保留关键业务决定；欢迎以一条真实工作流进入受控试点 |
| Delivery Context | 主要为讲解式商务介绍，亦可脱离讲解单独阅读 |
| Artifact Afterlife | 客户/伙伴评估、试点讨论和技术边界留档 |
| Reading Mode | balanced |
| Content Strategy | balanced default；基于真实仓库内容重组叙事，不添加未核验案例、指标或生产承诺 |
| Design Style | swiss-minimal；严格网格、留白、紫色品牌区与橙色强调点 |
| Formula Policy | text-only |
| AI Image Acquisition Path | not applicable |
| Generation Mode | continuous |
| Spec Refinement | disabled |
| Created Date | 2026-07-28 |

## II. Canvas Specification

| Property | Value |
| --- | --- |
| Format | PPT 16:9 |
| Dimensions | 1280 × 720 |
| viewBox | `0 0 1280 720` |
| Margins | 72 px safe margin |
| Content Area | x=72..1208, y=48..672 |

## III. Visual Theme

### Theme Style

- **Mode**: narrative
- **Visual style**: swiss-minimal
- **Theme**: NanoClaw 产品工作流；用紫色建立品牌识别，用橙色标记需要人确认的动作
- **Tone**: 专业、克制、可信、可验证

### Color Scheme

| Role | HEX | Purpose |
| --- | --- | --- |
| Background | #F5F5F7 | 页面主背景，来自产品页 |
| Secondary background | #EEEAF8 | 紫色浅底、分区和流程背景 |
| Primary | #7760A6 | 品牌紫色、标题重点和界面标记 |
| Accent | #FF6B35 | 工作区强调色，表示人工确认或行动 |
| Secondary accent | #172033 | 深色结构区、技术架构和高对比文字 |
| Body text | #5F6470 | 正文、脚注与限制说明 |

## IV. Typography System

### Font Plan

| Role | Chinese | English | Fallback tail |
| --- | --- | --- | --- |
| Title | Microsoft YaHei | Arial | sans-serif |
| Body | Microsoft YaHei | Arial | sans-serif |
| Annotation | Microsoft YaHei | Arial | sans-serif |
| Label | Microsoft YaHei | Arial | sans-serif |

- **Title stack**: Microsoft YaHei, Arial, sans-serif
- **Body stack**: Microsoft YaHei, Arial, sans-serif
- **Annotation stack**: Microsoft YaHei, Arial, sans-serif
- **Label stack**: Microsoft YaHei, Arial, sans-serif

### Font Size Hierarchy

| Purpose | Anchor Size (px) |
| --- | ---: |
| Body | 24 |
| Title | 42 |
| Subtitle | 30 |
| Annotation | 16 |
| Label | 20 |

## V. Layout Principles

### Page Structure

- **Header area**: 页面编号、短标签和结论式标题左对齐；标题最多两行
- **Content area**: 12 列隐式网格；用一个主视觉或一个结构图承载页面结论
- **Footer area**: NanoClaw 字标、来源类别或“待补充”说明，保持轻量

### Spacing Specification

| Element | Current Project |
| --- | --- |
| Safe margin | 72 px |
| Content block gap | 24 px |
| Icon-text gap | 12 px |

## VI. Icon Usage Specification

- **Primary bundled library**: none
- **Brand-logo library**: none

| Purpose | Icon Path | Page |
| --- | --- | --- |

## VIII. Image Resource List

| Filename | Dimensions | Ratio | Purpose | Type | Layout pattern | Crop Policy | Acquire Via | Status | Reference | text_policy | page_role |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

## IX. Content Outline

### Part 1: 为什么现在需要受控的 AI 工作流

#### Slide 01 - 把分散的工作，推进成结果

- **Audience move**: 从“又一个 AI 聊天工具”转为“一个能把询盘推进成结果的业务工作台”
- **Layout**: 海报式封面；左侧大标题，右侧用节点和连线构成 RFQ 草稿流程视觉
- **Title**: 把分散的工作，推进成结果。
- **Core message**: NanoClaw 面向外贸询盘、企业知识检索与客户协作，重点是让 AI 找到正确资料、调用正确工具，并把不确定的对外动作留给人确认。
- **Content**: NanoClaw；AI 工作流项目管理；外贸询盘 / 企业知识检索 / 客户协作；脚注“内容来自当前仓库，未核验案例与指标标注为待补充”。
- **Cover impact**: Hook = “把分散的工作，推进成结果”；Composition = 高对比文字海报 + 右侧 RFQ 状态节点视觉，不使用通用标题页结构。

#### Slide 02 - 信息分散并不会自动变成业务进展

- **Audience move**: 从感知“信息很多”转为识别三个结构性阻塞点
- **Layout**: 三段纵向问题结构，左侧用大号 01/02/03 建立节奏
- **Title**: 信息分散并不会自动变成业务进展
- **Core message**: 上下文断裂、决策不可追溯和自动化越界共同阻塞团队推进。
- **Content**: 01 上下文断裂——询盘、产品知识和历史对话分开；02 决策不可追溯——不确定字段缺少证据与负责人；03 自动化越界——系统替人发送或批准，失去最后一道安全闸门。

#### Slide 03 - NanoClaw 的定位不是聊天，而是受控业务闭环

- **Audience move**: 从问题认知转为理解产品的边界与价值
- **Layout**: 中央一句定位，左右两侧分别呈现“AI 负责”和“团队负责”
- **Title**: NanoClaw 的定位不是聊天，而是受控业务闭环
- **Core message**: AI 负责整理、检索和生成草稿；团队保留确认、审批和对外承诺。
- **Content**: 多入口消息进入统一 Gateway；内部工作台与独立客户门户分开；明确动作继续，模糊动作停在 `pending_confirmation`。

### Part 2: 产品能力与使用流程

#### Slide 04 - 五类能力把询盘、知识和协作连成一条线

- **Audience move**: 从产品定位转为看到可落地的能力组合
- **Layout**: 5 个模块沿一条横向工作流排列，重点突出 RFQ 与 RAG
- **Title**: 五类能力把询盘、知识和协作连成一条线
- **Core message**: 产品能力覆盖询盘提取、业务查询、知识检索、邮件审批和记忆隔离。
- **Content**: RFQ 字段与证据提取；产品/MOQ/库存/业务数据查询；PDF/文本知识库、Parent/Child、混合召回、页码引用；IMAP 收件与 SMTP 受控投递；内部 Agent / Customer Agent / 工作区记忆隔离。

#### Slide 05 - 使用流程：先整理，再确认，再交付

- **Audience move**: 从“有哪些能力”转为能够复述一条安全工作流
- **Layout**: 4 步流程图；橙色只出现在人工确认节点
- **Title**: 使用流程：先整理，再确认，再交付
- **Core message**: NanoClaw 把不确定性显式化，避免未经确认的承诺自动外发。
- **Content**: 01 接住信息（邮件或对话进入同一工作流）；02 提取与检索（结构化 RFQ，关联知识库引用）；03 人工确认（缺失、冲突或不确定字段停在 `pending_confirmation`）；04 推进交付（审批后进入受控发送）。

#### Slide 06 - 技术架构让多入口与权限边界同时成立

- **Audience move**: 从产品流程转为理解合作所需的技术骨架
- **Layout**: 左侧渠道，中部 MessageBus/Gateway/Agent，右侧业务工具/RAG/数据层
- **Title**: 技术架构让多入口与权限边界同时成立
- **Core message**: 统一路由不等于统一权限；权限在 Agent 组装、数据查询和输出校验三层生效。
- **Content**: 渠道：CLI/Web/QQ/飞书/邮件/客户门户；中枢：MessageBus → Gateway → Internal Agent / Customer Agent；能力：本地受控工具、MCP、Workspace Memory、公开只读工具；数据：SQLite 默认，MySQL/pgvector/Milvus/Elasticsearch 显式可选；技术基线：Python 3.11.9、FastAPI 0.136.1、MCP 1.27.0、Docker Compose。

### Part 3: 为什么值得评估

#### Slide 07 - 安全边界写在服务端，而不是只写在提示词里

- **Audience move**: 从“能做什么”转为判断“能否安全地做”
- **Layout**: 深色安全页；四条规则围绕中心“服务端门禁”展开
- **Title**: 安全边界写在服务端，而不是只写在提示词里
- **Core message**: 客户数据隔离、公开检索门禁和人工确认机制是产品结构的一部分。
- **Content**: 客户查询按账号/租户/用途/会话/公开分类过滤；Customer Agent 不挂载 Shell、内部文件、邮件、MCP、内部记忆或原始 SQL；精确库存/内部价格/成本/客户/报价不会进入公开结果；外部 Embedding、Rerank、SMTP 必须显式批准；RAG 外部后端故障不会静默切换数据源继续回答。

#### Slide 08 - 三个产品入口，覆盖内部、客户与管理协作

- **Audience move**: 从抽象架构转为形成可见的产品界面印象
- **Layout**: 三栏界面示意，复用真实页面的 N 字标、紫色产品页、橙色工作区令牌；真实运行截图若未提供则明确标注待补充
- **Title**: 三个产品入口，覆盖内部、客户与管理协作
- **Core message**: NanoClaw 已在仓库中形成营销首页、完整内部工作台和独立客户门户三类界面入口。
- **Content**: 营销首页：产品介绍与注册入口；内部工作台：对话、知识库、邮箱和业务协作；客户门户：客户对话、参考汇率、联系我们和客户登录；说明“真实客户数据、授权截图与公开案例：待补充”。

#### Slide 09 - 典型应用场景从一条真实工作流开始

- **Audience move**: 从界面印象转为把能力映射到合作试点
- **Layout**: 三个场景并列，每个场景给出输入、受控动作和产出
- **Title**: 典型应用场景从一条真实工作流开始
- **Core message**: 最适合从询盘报价、知识检索或邮件审核中的一条流程启动试点。
- **Content**: 场景 A 外贸询盘与报价：RFQ → 产品/库存 → 报价草稿 → 审批；场景 B 企业知识检索：PDF/文本导入 → 复核 → Parent/Child 混合检索 → 页码引用；场景 C 邮件协作：IMAP 收件 → MIME 安全解析 → RFQ 审核 → 受控投递；客户名称、前后对比和指标：待补充。

### Part 4: 当前状态与下一步

#### Slide 10 - 当前完成情况：本地实现与技术门禁已形成基线

- **Audience move**: 从“可用想象”转为理解已完成、限制与生产边界
- **Layout**: 左侧完成度与证据，右侧限制与待验收；避免把本地通过写成生产就绪
- **Title**: 当前完成情况：本地实现与技术门禁已形成基线
- **Core message**: 多项核心能力已完成本地验证，但生产适配、真实模型质量和运营安全复验仍未完成。
- **Content**: 已完成本地验证：PDF 异步导入与状态可见化、SQLite 持久知识索引、OCR、客户 Agent 隔离、RAG PDF M0-M6；工作区 Agent 记忆闭环 92%，默认关闭；Docker M6 98%，技术门禁通过，凭据轮换与复验待完成；生产级多实例、真实 Embedding/Rerank/OCR、客户生产鉴权、红队/现场验收待完成。

#### Slide 11 - 下一步：从本地可验证走向受控试点

- **Audience move**: 从状态认知转为明确下一步合作动作
- **Layout**: 三阶段路线：安全复验 → 生产适配 → 真实试点；右下角保留“待补充”清单
- **Title**: 下一步：从本地可验证走向受控试点
- **Core message**: 下一步不是扩大自动化范围，而是完成安全复验、生产适配和一条真实工作流的受控试点。
- **Content**: 01 安全复验：凭据轮换、服务重配、健康检查和验收重跑；02 生产适配：真实 Embedding/Rerank/OCR、数据库、多实例与监控；03 真实试点：客户账号、公开资料审批、现场验收、案例指标；客户案例、试点周期、商务方案：待补充。
- **Closing impact**: Takeaway = “让 AI 做整理，让团队做决定”；Composition = 三阶段路线收束到一个受控试点 CTA，不使用泛化的 Thank you 页。

## X. Speaker Notes Requirements

- **Filename**: match each SVG filename under `notes/`
- **Content**: 每页先复述页面结论，再补充仓库证据与边界；所有缺失案例、指标、截图和生产结论明确说“待补充”或“本地验证，不等于生产就绪”。
- **Total duration**: 12–15 minutes
- **Notes style**: formal, conversational
- **Presentation purpose**: inform, explain, persuade, align
