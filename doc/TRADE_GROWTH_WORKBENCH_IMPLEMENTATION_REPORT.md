# NanoClaw 外贸增长工作台实施报告

> 状态：本地技术实现完成；生产验收未完成  
> 日期：2026-07-28（Asia/Shanghai）

## 交付结果

- 已清理被取消 M1 的 `006_trade_case_workflow.sqlite.sql` 与 `trade_case_repository.py`，保留 `trade-case.v1` M0 契约。
- 已将 10 个外贸 Skill 与 `trade-workflow-router` 完整放入项目 `skills/`，报价 HTML 模板和 Skill 参考资料一并保留。
- 已新增环回地址专用“外贸增长作业台”、统一阶段结果、输入原件导入、持久任务、暂停/恢复/重试、证据与风险展示、邮件双动作门禁、报价审批和 artifact 下载。
- SQLite 默认自动执行幂等迁移；MySQL 8 提供显式 `--check` / `--apply`、必需表列检查及 `FOR UPDATE SKIP LOCKED` 领取实现。
- 开发邮件使用独立不可变 Outbox；发送前重新校验草稿版本/哈希、退订状态、证据收件人、健康外发账号及白名单。One-shot Worker 复用现有 `SmtpSslSender`，但应用不会自动创建或启动它。
- 报价使用权威产品扩展资料和有效、已批准的版本化价格规则做确定性计算；生成 JSON、带“待确认”的 HTML 和 XLSX，并为每个原始文件登记 SHA-256。
- 公共 Web/客户门户不注册工作台 API。专用工作空间若尝试以非环回地址启动，会在 `start()` 前失败关闭。

## 十阶段结果、证据、风险和下一阶段输入

| 阶段 | 已实现结果 | 证据来源 | 当前风险 | 下一阶段所需输入 |
|---|---|---|---|---|
| product-loader | 数据库优先整理 SKU、规格、MOQ、包装、认证、交期和有效价格规则；输出 `safe_to_quote` | `products`/`ops_product`、`trade_product_profile`、`trade_price_rule` | 现有种子 SKU 为 `demo_only` | 正式产品扩展资料、已批准价格规则 |
| prospect-discovery | 只接受上传名单、明确 URL、采集 API/白名单配置；无来源只生成搜索任务 | `DISCOVERY.yaml`、导入快照、明确来源 URL | 未执行真实海外潜客采集 | 目标市场、白名单 URL/API 或名单 |
| prospect-list-enrichment | 域名优先去重，标准化公司/国家/网站/联系方式并合并来源 | 原始不可变导入文件、行级来源 URL | 无官网/来源的行进入待复核 | 可研究的公司网址及来源 |
| company-research | 提取可观察业务类型、产品重合、公开联系线索、红旗和置信度 | 官网抓取页或明确标记的用户提供页面、内容哈希 | 用户提供页面与工作台抓取证据分级 | Home/About/Product/Catalog/Contact 页面 |
| prospect-scoring | 固定执行 40/20/15/10/10/-10；无证据封顶 D | 公司研究结果及其证据 | 分数是开发优先级，不是购买意图 | 市场匹配规则、联系人证据 |
| decision-maker-finder | 输出公开岗位、姓名/邮箱/电话线索；缺失明确为“没有” | 公开页面 URL 与摘录 | 格式有效/域名匹配不等于 API 验证 | 联系人验证规则或已批准验证 API |
| email-crafting | 仅 A/B 或人工覆盖 C 且有来源摘录时生成草稿 | 个性化证据、产品价值、签名、退订文本 | 草稿批准后仍未发送 | 人工批准；之后独立排队所需健康账号 |
| reply-classification | 单一回复分类、明确信号、商业缺项与建议；退订立即禁联 | 用户粘贴或已授权入站正文 | 分类仍需人工复核 | 真实买家回复、询价缺项 |
| follow-up-planner | 生成待办，不自动发送；D/暂停/退订不产生触达 | 最近有效动作、优先级、回复分类、持久退订状态 | 未接外部日历 | 已确认最近动作日期和状态 |
| quotation-generator | 精确 SKU、MOQ、有效价、条款、包装和 CIF/DDP 运费门禁；生成三类待审文件 | 产品/价格权威表、规则版本、artifact SHA-256 | 演示产品和缺字段永不成为正式报价 | 询价 SKU/数量/目的地、正式条款、运费 |

## 当前输入检查

现有可复用输入为 11 条演示 SKU、RFQ/报价/审批/邮件/跟进基础设施，以及兼容 OpenAI API 的 Provider 和本地模型接口。演示 SKU 统一视为 `demo_only`。

以下仍为“待补充”：

- 正式公司主体、品牌、地址、联系人签名。
- 真实尺寸、包装/箱规、重量、HS Code、认证及有效期。
- 正式阶梯价、币种、有效期、Incoterm、付款和样品规则。
- 目标国家、客户类型、语言、排除行业及当地外联合规规则。
- 获准公开来源 URL、采集 API 或 CSV/XLSX 潜客名单。
- 发件语气、退订文本、联系人验证规则。
- 具体公司网址、买家回复、SKU、数量、目的地和运费。

## 验收边界

- 工作台专项：`11 passed`；客户契约/业务迁移/邮件审批/工作流/身份定向回归：`129 passed`。
- 项目根测试：`517 passed, 4 skipped, 40 subtests passed`；另有 3 条既有 Windows Proactor/Starlette 警告，不是测试失败。
- 浏览器验收：1280×800 与 390×844 均无横向溢出；输入缺口、活动创建、阶段阻断结果、证据/风险/下一输入、暂停/恢复可见且可操作；控制台无 error。验收中发现并修复活动详情前 480px 隐藏占位问题。
- MySQL 当前为 DDL/接口/静态语义验收；未连接隔离 MySQL 做真实迁移或并发测试。
- 未调用真实模型、潜客采集 API、IMAP、SMTP 或外部联系渠道；未发送邮件、联系客户或发布报价。
- `SMTP accepted` 仅表示服务器接受，不代表实际送达；`outcome_unknown` 不自动重试。
- 环回工作台的 `local_operator` 不是生产人员身份。局域网/公网部署前必须增加真实认证、授权和审计归属。
