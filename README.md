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

```bash
cd backend
python -m pip install -r requirements.txt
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

Unity：见 `unity/NpcAgent/README.md`（Plane + Cube + Capsule，两天能跑通）。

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

## 4. 验收线（当前状态：**待实测**）

| 指标 | 验收线 | 判定方式 | 现状 |
| --- | --- | --- | --- |
| Top-3 召回 | ≥ 80% | 8 条口语改写正样本，命中任一前 3 即算 | 待跑 `eval_rag.py` |
| OOC 率 | 连续 10 轮 = 0 | 规则判定器（现代词/自称/自我暴露/情绪矛盾） | 待跑 `eval_all.py --ooc-rounds 10` |
| 拒答正确率 | 100% | **双约束**：4 条边界负样本全拒 + 8 条召回正样本零误拒 | 待跑 |
| 事件触发 | ≥ 90% | 3 条标注期望事件的用例命中率（样本少，报告会提示） | 待跑 |
| JSON 解析失败率 | < 5% | 重试一次后仍失败计数 | 待跑 |
| 端到端延迟 | P50 < 3s | HTTP 请求发出 → JSON 解析成功，排除 Unity 渲染 | 待跑 |

**不写"首 token"、不写"流式"**——MVP 没做，写了就是给自己挖坑。
数字一律等 `eval_all.py` 跑出来再填，简历只写真值。

## 5. 简历措辞（诚实版）

> 独立设计并实现游戏 AI NPC 系统：以角色卡 + 世界观 RAG 分层抑制 OOC，构建「LLM 辅助生成 + 自动化校验 + 人工审核」的内容生产管线（43 条结构化知识块）；设计 reply/emotion/action/affection 结构化协议，把对话映射为好感度与游戏事件，驱动 Unity 状态机（低好感撒谎、敌视追击、信任给道具）；实现滑动窗口 + 摘要的长期记忆与三层拒答，20+ 条测试集上 Top-3 召回 __%、OOC __ 次、P50 __ms。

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
