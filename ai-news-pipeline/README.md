# Agent-Pipeline — AI Agent 驱动的资讯自动化系统

> 从 0 到 1 构建的全链路 AI Agent 工作流，在确定性 Pipeline 骨架中嵌入 LLM 决策节点、工具调用与 RAG 记忆模块，实现"感知 → 决策 → 行动"闭环。

---

## 核心亮点（面试向）

| 能力 | 技术实现 | 面试考察点 |
|------|---------|-----------|
| **Agent 决策节点** | LLM 自主评分 (1-5)，≥4 分自动触发联网搜索 + 深度分析 | 理解 Agent 的"感知-决策-行动"循环，能讲清楚决策阈值设计和 Fallback 策略 |
| **工具调用 (Tool Use)** | 可扩展工具层，Agent 根据评分结果自动编排搜索工具调用 | 理解 Function Calling 原理，工具注册/发现/调用全链路 |
| **RAG 记忆模块** | ChromaDB 向量存储 + 余弦相似度检索，7 天滑动窗口 | 理解 Embedding → 存入 → 检索 → 增强生成 的完整 RAG 流程 |
| **Prompt 体系** | 结构化输出 (JSON Schema)、评分、分类、深度分析四套 Prompt 模板 | 能解释 Prompt 设计原则：角色设定、输出约束、容错处理（Markdown 代码块清洗） |
| **工程可用性** | 全链路重试、异常隔离（单条失败不中断整批）、审计日志 | 理解工程化思维：稳定 > 炫技 |

---

## 系统架构

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Agent-Pipeline (main.py)                      │
│                                                                     │
│   ┌──────────┐   ┌───────────┐   ┌──────────────┐                  │
│   │ 阶段 1   │──→│ 阶段 2    │──→│   阶段 3     │                  │
│   │ 数据采集 │   │ 结构化处理 │   │  Agent 决策  │                  │
│   │ NewsAPI  │   │ DeepSeek   │   │              │                  │
│   └──────────┘   └───────────┘   │ ①重要性评分  │                  │
│                                   │ ②工具调用决策│                  │
│                                   │ ③联网搜索   │                  │
│                                   │ ④深度分析   │                  │
│                                   │ ⑤记忆检索   │                  │
│                                   └──────┬───────┘                  │
│                                          │                          │
│   ┌──────────┐   ┌───────────┐   ┌──────┴───────┐                  │
│   │ 阶段 6   │←──│   阶段 5   │←──│   阶段 4     │                  │
│   │ 邮件分发 │   │ 报告生成   │   │  趋势分析    │                  │
│   │ +记忆存储│   │ CSV+HTML   │   │  DeepSeek    │                  │
│   └──────────┘   └───────────┘   └──────────────┘                  │
│                                                                     │
│   ┌────────────── 支撑层 ──────────────┐                            │
│   │  tools.py     memory.py   agent.py │                            │
│   │ (搜索工具)    (ChromaDB)  (决策层) │                            │
│   └────────────────────────────────────┘                            │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 功能详解

### 1. Agent 决策节点 (`agent.py`)

这是系统从"工作流"升级为"Agent"的核心模块：

```
每条新闻
  │
  ├─→ Step 1: LLM 评分（1-5）
  │     5 = 头部公司重大发布 / 政策变化 / 10 亿美元以上融资
  │     4 = 重要产品发布 / 技术突破 / 大额融资
  │     3 = 中型公司动态 / 行业报告 / 新工具发布
  │     2 = 小更新 / 一般报道
  │     1 = 无关内容
  │
  ├─→ Step 2: 决策节点
  │     if score >= 4:
  │         → 🔍 触发联网搜索 (DuckDuckGo)
  │         → 🧠 LLM 基于搜索上下文生成深度分析 (80-120字)
  │     else:
  │         → ⏭ 跳过深度分析
  │
  └─→ Step 3: 记忆检索
        → 查询 ChromaDB 中历史相似话题
        → 余弦距离 < 0.3 → 📈 持续话题
        → 否则 → 🆕 新话题
```

**设计考量：**
- 决策阈值选在 4 分（而非 3 分），避免低价值新闻浪费搜索资源
- 搜索失败或深度分析失败不影响其他新闻处理（单条隔离）
- 每步决策写入审计日志 (`debug_audit_*.json`)，可完整回溯

### 2. RAG 记忆模块 (`memory.py`)

```
存入阶段（每次运行结束）:
  新闻摘要 → ChromaDB Embedding → 向量存入 chroma_db/

检索阶段（每轮运行开始）:
  新新闻摘要 → Embedding → 余弦相似度检索
    → Top-3 历史相似新闻
    → 距离 < 0.3 判为同一话题 → 标注 📈持续话题
    → 距离 ≥ 0.3 → 标注 🆕新话题

自动维护:
  - 7 天滑动窗口，超期数据自动清理
  - python main.py --inspect-memory 查看记忆库状态
```

**为什么不用 LangChain 的 Memory？**
- ChromaDB 原生 API 更轻量，少一层抽象
- 手写检索-判断逻辑，面试时能讲清楚每一步
- LangChain 的 ConversationBufferMemory 是为对话设计的，不适合"新闻归档检索"这个场景

### 3. 工具调用层 (`tools.py`)

```python
# 工具注册与调用完全解耦
def search_web(query: str, max_results: int = 3) -> list[dict]:
    """Agent 决策节点触发时调用的搜索工具"""
    # 使用 DuckDuckGo（免费，无需 API Key）
    # 返回 {title, url, snippet} 结构化数据
```

设计原则：**工具与决策分离**。Agent 层只负责"要不要调用"，工具层只负责"怎么调用"。新加一个工具（如网页抓取、数据库查询）只需在 `tools.py` 加一个函数，Agent 层无需修改。

### 4. Prompt 体系

| 场景 | Prompt 类型 | 输出格式 | 容错处理 |
|------|-----------|---------|---------|
| 新闻结构化 | System Prompt + 用户输入 | JSON（中文标题、摘要、分类、重要性、评分） | Markdown 代码块自动清洗 + JSON parse fallback |
| 重要性评分 | 零-shot 分类 | 纯数字 1-5 | 非数字返回默认值 3 |
| 深度分析 | 搜索上下文 + 分析指令 | 纯文本 80-120 字 | 重试 2 次 |
| 趋势分析 | 全部新闻列表 + 话题标注 | Markdown 章节结构 | HTML 渲染前 MD→HTML 转换 |

### 5. 调试与可观测性

```bash
# 正常运行
python main.py --run-once

# 调试模式：控制台打印每条新闻的评分、决策、记忆匹配结果
python main.py --run-once --debug

# 查看 ChromaDB 记忆库状态（总条数、日期分布、最近样本）
python main.py --inspect-memory
```

**审计文件 (`debug_audit_YYYYMMDD.json`)** 记录每条新闻完整决策链：
- 评分依据（原始标题 + 摘要）
- 搜索触发条件与搜索结果来源
- 记忆匹配详情（历史标题、日期、余弦距离）
- 深度分析内容截断预览

---

## 技术栈

| 组件 | 技术选型 | 选型理由 |
|------|---------|---------|
| 大模型 | DeepSeek (deepseek-chat) | 性价比高，中文能力强 |
| 数据源 | NewsAPI | 标准 REST API，免费版可用 |
| 搜索工具 | DuckDuckGo Search | 免费，无需 API Key，隐私友好 |
| 向量数据库 | ChromaDB | 轻量级，纯本地，零配置，Python 原生支持 |
| 任务调度 | schedule | 进程内轻量调度，适合单机场景 |
| 邮件分发 | SMTP (QQ 邮箱 SSL 465) | 国内通用，Python 标准库支持 |
| 配置管理 | python-dotenv | 密钥与代码分离 |
| 环境 | Python 3.10+ | 无需额外运行时依赖 |

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置 API Key

编辑 `.env` 文件：

```env
NEWS_API_KEY=你的NewsAPI密钥         # https://newsapi.org/register
DEEPSEEK_API_KEY=你的DeepSeek密钥    # https://platform.deepseek.com/
EMAIL=你的QQ邮箱@qq.com
EMAIL_PASSWORD=QQ邮箱SMTP授权码       # 非QQ密码，需在邮箱设置中获取
TO_EMAIL=收件人邮箱@qq.com
```

### 3. 运行

```bash
# 执行一次
python main.py --run-once

# 执行一次 + 详细日志
python main.py --run-once --debug

# 查看记忆库
python main.py --inspect-memory

# 持续运行（立即执行一次 + 每天早上 9:00 自动执行）
python main.py
```

---

## 项目结构

```
ai-news-pipeline/
├── main.py                  # 总控：6 阶段编排 + 定时调度
├── fetch_news.py            # 数据层：NewsAPI 新闻拉取（含限流重试）
├── process_news.py          # 处理层：LLM 结构化提取 + 去重 + 重要性评分
├── agent.py                 # 决策层：Agent 决策节点 + 工具调用编排 + 审计日志
├── tools.py                 # 工具层：可扩展工具注册（搜索等）
├── memory.py                # 记忆层：ChromaDB 向量存储/检索/清理
├── analyze_trend.py         # 分析层：LLM 综合趋势分析（含话题热度）
├── generate_files.py        # 呈现层：CSV 日报 + HTML 趋势报告生成
├── send_email.py            # 分发层：SMTP 邮件发送（HTML 正文 + 附件）
│
├── .env                     # 配置文件（不提交 Git）
├── requirements.txt         # Python 依赖
├── README.md                # 本文件
│
├── chroma_db/               # ChromaDB 数据目录（自动生成，不提交 Git）
├── pipeline.log             # 运行日志（自动生成）
├── debug_audit_*.json       # Agent 决策审计文件（自动生成）
├── AI资讯日报_*.csv          # 日报输出（自动生成）
└── AI趋势报告_*.html         # 报告输出（自动生成）
```

---

## 输出示例

### CSV 日报（Excel 可打开）

| title_cn | summary | category | importance | importance_score | trend_hint |
|----------|---------|----------|------------|-----------------|------------|
| 苹果WWDC26将推出全新Siri聊天机器人 | 苹果将在WWDC26发布全新AI驱动的Siri | 产品应用 | 高 | 5 | 🆕 新话题 |
| 台积电CEO：AI芯片供不应求将持续数年 | 台积电董事长表示AI芯片需求远超供应能力 | 行业动态 | 高 | 5 | 📈 持续话题（曾在 06-06 出现） |
| ... | ... | ... | ... | ... | ... |

### HTML 趋势报告

- 统计仪表盘（总数、高/中/低重要性、新话题数）
- LLM 生成的三大核心趋势分析
- 话题热度变化（升温/降温）
- 🔬 深度分析专区（高分新闻 + 搜索来源链接 + AI 深度解读）

---

## FAQ

**Q: 和单纯的调用 LLM API 有什么区别？**
A: 不是"用户提问 → LLM 回答"，而是系统**自动决策**——LLM 评分、判断要不要搜索、检索记忆、编排工具调用，全流程无人工干预。这是 Agent 和 Chatbot 的本质区别。

**Q: ChromaDB 数据存在哪？**
A: `chroma_db/` 目录下，纯本地存储，不联网，7 天自动清理。

**Q: 为什么不用 LangChain？**
A: 本项目刻意不引入 LangChain 等框架，目的是**从底层理解 Agent 每一环**（工具注册、决策链路、记忆检索）。理解原理后再用框架事半功倍，反之则变成调包侠。核心模块（`agent.py` + `memory.py` + `tools.py`）加起来不到 300 行，可控可解释。

**Q: 怎么扩展新功能？**
A:
- 加新数据源 → 在 `fetch_news.py` 加一个爬虫函数
- 加新工具 → 在 `tools.py` 加一个函数，`agent.py` 决策节点挂载
- 加新输出格式 → 在 `generate_files.py` 加一个生成器
- 换其他 LLM → 改 `_call_llm()` 的 API 端点即可
