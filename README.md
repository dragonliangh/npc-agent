# NPC Agent — 会撒谎的游戏 NPC

一个可自由对话的游戏 NPC 系统：**结构化输出（reply / emotion / action / affection）把不确定的 LLM 输出，翻译成游戏能消费的确定性事件**，再由 Unity 灰盒把事件变成可见后果——好感变化、线索抛出、变红追击。

> 一句话卖点：**这是个会骗人的 NPC，玩家得靠观察他的表情判断真假。**

与"纯 RAG 问答机器人"的分水岭不在检索，而在**输出驱动状态机**：对话结果会改变游戏世界。

---

## 1. 它长什么样

```
玩家 --WASD/E--> Unity 灰盒 --HTTP JSON--> FastAPI --+
                                                     ├─ 记忆（滑动窗口 + 摘要）
                          ← {reply, emotion,       ├─ RAG（bge-m3 + Chroma，Top-3）
                             action, affection}    ├─ 角色卡（孙悟空 system prompt）
                                                     ├─ 三层拒答（词表 / 阈值 / 输出校验）
                                                     └─ 状态库（SQLite：好感/任务/背包）
```

- **后端是唯一状态真相源**：好感、任务、背包落 SQLite，每次响应回传快照；Unity 只渲染，不改数值。
- **双壳**：CLI（评测/调试）+ Unity 灰盒（演示）；内核 `core/` 不依赖 FastAPI，两条链路共用同一套逻辑。
- **MVP 非流式**：一次性 JSON + 客户端打字机；真流式（SSE）归 P2。

## 2. 快速开始

依赖装进项目自己的虚拟环境，别指望系统 Python 里已经有（Windows 上 PATH 里的 `python` 经常是另一个解释器，会报 `No module named 'dotenv'`）：

```powershell
cd D:\python\npc-agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

之后所有命令都用 `.\.venv\Scripts\python.exe`，或先 `.\.venv\Scripts\Activate.ps1` 激活。

```bash
cd backend
copy .env.example .env          # 最少填一把 SILICONFLOW_API_KEY（见 2.0）

python -m pytest -q             # 45 条离线测试，不需要 Key
python scripts/check_provider.py        # 自检：Key / 模型名 / JSON 稳定性 / 向量维度
python cli.py health            # 看配置与索引状态
python scripts/ingest.py        # 知识块入库（需向量 Key）
python scripts/calibrate_threshold.py   # 标定拒答阈值 → data/calibration.json
python scripts/eval_rag.py      # Top-3 召回
python scripts/eval_all.py      # 端到端评测 → reports/eval_report.json

python -m uvicorn app.main:app --port 8000   # 起服务（Unity 连这个）
python cli.py chat              # 或直接用 CLI 聊
```

Unity：工程已就绪，`unity/NpcAgent/README.md`；打开即自动生成灰盒场景（`Assets/Editor/GreyboxBuilder.cs`），只需装 Unity 2022.3 LTS。

### 2.0 只用一把硅基流动 Key（最省事的组合）

硅基流动同时提供对话与向量，一把 Key 就能跑全套：

```ini
CHAT_PROVIDER=siliconflow
EMBED_PROVIDER=siliconflow
SILICONFLOW_API_KEY=sk-xxxx
SILICONFLOW_BASE_URL=https://api.siliconflow.cn/v1
SILICONFLOW_CHAT_MODEL=deepseek-ai/DeepSeek-V3
EMBEDDING_MODEL=BAAI/bge-m3
```

说明：

1. 对话默认 `deepseek-ai/DeepSeek-V3`（模型 ID 在模型广场可查；若报 404 说明该型号下架或需 `Pro/` 前缀，换一个当前在售的即可）。
2. 支持 `response_format=json_object` 的模型会用 JSON mode；不支持的会回 400，客户端自动摘掉该字段并降级为 prompt 约束，不需要你改配置。
3. 一把 Key 只适合"跑通 + 演示"。真要做 23 条端到端评测，免费额度会限流，延迟可能压不住 P50<3s；到那一步再考虑换回 DeepSeek 直连。
4. **余额为 0 时对话会直接 `http 402 account balance insufficient`**（连 Flash/小模型也一样，余额必须为正）。向量侧 bge-m3 在少量调用下通常还能跑——所以会出现"索引建好了、对话却 402"的割裂状态。此时要么充值，要么把 `CHAT_PROVIDER` 换成 `deepseek`、`EMBED_PROVIDER` 保持 `siliconflow`（两把 Key 分工，各干各擅长的事）。

### 2.1 用智谱 GLM（一把 Key 跑全套）

`.env` 改成：

```ini
CHAT_PROVIDER=zhipu
EMBED_PROVIDER=zhipu
ZHIPU_API_KEY=<你的 Key>
ZHIPU_MODEL=glm-4.7        # glm-4 / glm-4-0520 已不在当前模型清单
```

三个必须知道的差异（代码里已经处理，但你得知道为什么）：

1. **GLM-4 系列不支持 `response_format=json_object`**（智谱文档：仅 GLM-5.3 及以上支持）。所以 provider 预设里关掉了 JSON mode，靠 prompt + `protocol.py` 的容错解析（剥 ```json 围栏、截取花括号）兜；若服务端仍报 400，客户端会自动去掉该字段重试一次。
2. **JSON 失败率要实测**。没有 json mode 的模型，失败率可能超过 5% 的验收线——这正是 `eval_all.py` 里 `json_failure_rate` 的用途；超了就换 `glm-4.7` 或回到 DeepSeek。
3. **换 embedding provider 必须重新 `ingest.py`**：bge-m3 与 embedding-3 维度不同，旧索引作废。先 `rm -r data/chroma` 或 `ingest.py --reset`。

### 2.2 用 NVIDIA NIM（build.nvidia.com 的 `nvapi-` Key）

**结论：可以，但建议只换对话层，别换向量层。**

`.env` 改成：

```ini
CHAT_PROVIDER=nvidia
EMBED_PROVIDER=zhipu          # 或 siliconflow，保持原样
NVIDIA_API_KEY=nvapi-xxxx
NVIDIA_MODEL=deepseek-ai/deepseek-v3.1
```

为什么是这个组合：

1. **对话层能直接接**：NIM 暴露 OpenAI 兼容的 `/v1/chat/completions`（`https://integrate.api.nvidia.com/v1`），`ChatClient` 只是换 base_url + 模型名，代码架构不用动。中文表现可选的模型：`deepseek-ai/deepseek-v3.1`、`qwen/qwen3-32b`、`moonshotai/kimi-k2`。
2. **JSON 约束是"弱保证"**：NIM 接受 `response_format={"type":"json_object"}`，但官方明确说它只保证"任意合法 JSON，可以是空 JSON"，推荐用 `nvext.guided_json` 传 JSON Schema。本项目用的是 prompt 约束 + `protocol.py` 容错 + 空内容重试 + 失败重试，够用；想更硬可以把 schema 塞进 `guided_json`（属于优化项，不是必需）。
3. **向量层不建议用 NVIDIA**：`nvidia/llama-3.2-nv-embedqa-*` 是英文 QA 语料训的，中文知识库召回会明显掉点；而且它强制 `input_type=passage|query`（官方警告：用错会大幅掉召回、索引与查询必须分开）。代码里已经实现了这个区分（`EmbeddingClient.embed(..., kind=...)`，检索走 `query`、入库走 `passage`），但**中文场景仍然推荐 bge-m3 或 embedding-3**。
4. **免费额度有限流**：build.nvidia.com 的免费 credits 有 RPM 上限，端到端 23 条 + OOC 10 轮跑之前，先 `python scripts/check_provider.py` 看单次延迟；超 3s 就别指望 P50 达标。

要全 NVIDIA（对话 + 向量）：

```ini
CHAT_PROVIDER=nvidia
EMBED_PROVIDER=nvidia
NVIDIA_API_KEY=nvapi-xxxx
EMBEDDING_MODEL=nvidia/llama-3.2-nv-embedqa-1b-v2
```

然后必须 `python scripts/ingest.py --reset` 重建索引（维度变了），再 `calibrate_threshold.py` 重新标定阈值 —— 换了 embedding，旧阈值不再成立。

## 3. 目录

```
backend/
  app/
    core/       dialogue / persona / rag / memory / protocol / cache / guard / state
    infra/      llm_client（DeepSeek/GLM/NIM）/ embedder（bge-m3/embedding-3/nv-embedqa）/ db（SQLite + Chroma）
    api/        routes.py（只做校验与状态码）
    wiring.py   装配（cli / HTTP / 脚本共用）
    main.py     FastAPI 入口
  data/         characters / chunks(43 条) / tests(23 条) / calibration.json
  scripts/      ingest / calibrate_threshold / eval_rag / eval_all / check_provider
  tests/        45 条离线测试
unity/NpcAgent/Assets/Scripts/   5 个 C# 脚本 + 搭建说明
docs/           P0-summary / contract / design / gameplay
```

## 4. 验收线（全部已实测）

2026-12-23 实测环境：硅基流动单 Key，对话 `deepseek-ai/DeepSeek-V3`、向量 `BAAI/bge-m3`（1024 维），本机纯 CPU 检索。

| 指标 | 验收线 | 判定方式 | 实测结果 |
| --- | --- | --- | --- |
| Top-3 召回 | ≥ 80% | 8 条口语改写正样本，命中任一前 3 即算 | **100%（8/8）** |
| 阈值标定 | — | 正/负样本 Top-1 相似度扫描取平衡点 | **0.494，TPR=100%、TNR=100%** |
| OOC 率 | 连续 10 轮 = 0 | 规则判定器（现代词/自称/自我暴露/情绪矛盾） | **0（10 轮全清）** |
| 拒答正确率 | 100% | **双约束**：4 条边界负样本全拒 + 8 条召回正样本零误拒 | **双向 100%** |
| 事件触发 | ≥ 90% | 3 条标注期望事件的用例命中率（样本少，报告会提示） | **100%（3/3）** |
| JSON 解析失败率 | < 5% | 重试一次后仍失败计数 | **0%（23/23 零失败）** |
| 端到端延迟 | P50 < 3s | HTTP 请求发出 → JSON 解析成功，排除 Unity 渲染 | **P50 2989ms，max 4647ms** |
| 记忆命中 | 报告项，未设验收线 | 事实在第 1 轮、提问在第 11 轮，靠摘要作答 | **100%（4/4）** |

**波动必须一起看**（同一代码连跑 5 次，结果不是恒定的）：

| 轮次 | 记忆 | 事件 | P50 | 结论 |
| --- | --- | --- | --- | --- |
| 1 | 25% | 100% | 2878ms | 8 项全 PASS（记忆是测试用例缺陷，见下） |
| 2 | 25% | 100% | 3401ms | P50 差 400ms 未过 |
| 3 | 75% | 100% | 3125ms | P50 未过；单条长尾 32.8s（平台排队） |
| 4 | 100% | 67% | 3025ms | 事件 2/3（p03 判定过严）、P50 未过 |
| 5 | 100% | 100% | 2989ms | 8 项全 PASS |

结论如实写：**功能项稳定（召回/拒答/OOC/JSON 五次都没掉），延迟项是临界的**——P50 在 2856–3401ms 之间抖，验收线 3000ms 正好卡在中间；长尾偶尔到 20–33s，是硅基流动共享额度的排队，不是本地代码耗时（本地检索 238ms、规则拒答 3–6ms）。

**记忆从 25% 修到 100%，改的是三处真问题，不是调参凑数**：
1. 摘要提示词太松（"必须保留数字/物件"改成逐条列举 + 禁止改写）；
2. 摘要块在 prompt 里没有约束力（补成"以下是你亲口说过的事，回答必须一致，不得改口"）；
3. 测试用例自己没控住变量：m04 的种子事实（石匣里的字条）与知识库（石匣=蟠桃核）冲突；m02/m04 默认好感 0 < 30，人设允许敷衍，测的根本不是记忆。改为固定好感 40、换成不冲突的"石床下压着金鳞"。

**不写"首 token"、不写"流式"**——MVP 没做，写了就是给自己挖坑。
上表数字全部来自 `reports/eval_report.json`，可复现：`python scripts/eval_all.py --ooc-rounds 10`。

## 5. 简历措辞（诚实版）

> 独立设计并实现游戏 AI NPC 系统：以角色卡 + 世界观 RAG 分层抑制 OOC，构建「LLM 辅助生成 + 自动化校验 + 人工审核」的内容生产管线（43 条结构化知识块）；设计 reply/emotion/action/affection 结构化协议，把对话映射为好感度与游戏事件，驱动 Unity 状态机（低好感撒谎、敌视追击、信任给道具）；实现滑动窗口 + 摘要的长期记忆与三层拒答，23 条测试集上 Top-3 召回 100%、连续 10 轮 OOC 0 次、端到端 P50 2.9–3.4s。

禁止写：**"全自动生产"**、**"流式输出"**、**"首 token 从 X 降到 Y"**（MVP 期未实现）。

## 6. 红线

- 不改数据契约字段（`docs/contract.md` 定死后要改必须走变更记录）
- 不引 LangChain（内核自己写，才说得清每一行）
- 不把裸 JSON 抛给 Unity（协议失败走降级话术）
- 不写"全自动"、不写"流式/首 token"
- 不硬编码 Key（`.env` 已 gitignore）
- 不为工程完备性牺牲玩法闭环

## 7. 文档

- `docs/P0-summary.md` — 项目意图与框架对齐（阶段门 P0 产物）
- `docs/contract.md` — 契约条目、判定方式、异常场景表、验收线
- `docs/design.md` — 模块划分、数据结构、四处取舍与被放弃的替代方案
- `docs/gameplay.md` — 好感分段、任务链、撒谎机制、emotion 的玩法语义
