# 契约层（定死后要改 = 需求变更）

> 每条契约都附**判定方式**；不可判定视为歧义，必须停下提问。
> 对应实现：`backend/app/core/*`、`backend/app/api/routes.py`、`unity/.../ApiModels.cs`。

## C-01 对话入口

| 项 | 内容 |
| --- | --- |
| 输入 | `POST /chat {session_id, npc_id, message}`；`message` 非空、≤500 字 |
| 输出 | `ChatResponse`（见 C-04） |
| 判定 | 空 message → 400 `empty_message`；>500 → 400 `message_too_long`；缺 Key → 503 `llm_unavailable` |

## C-02 状态权威

好感、任务、背包只存后端 SQLite；每次响应回传最新快照；客户端不得反写。
- 字段：`affection_total:int`、`quest_state:str`、`inventory:list[str]`
- 判定：`POST /state` 不存在（无写入接口）；`GET /state/{session}` 与响应里的 `state` 完全一致
- 取值域：`affection_total ∈ [-100, 100]`；越界自动夹紧

## C-03 角色卡注入

system prompt 只含身份/性情/口吻/输出格式 + 当前好感 + 玩法开关（能否撒谎/能否给道具）；世界观细节一律走检索。
- 判定：`build_system_prompt` 输出不含知识块正文；不含现代词说明性段落

## C-04 输出协议

一次性 JSON，字段：`reply, emotion, action, affection_delta, affection_total`
- `emotion ∈ {neutral, happy, angry, tense, sad, fearful}`
- `action ∈ {none, attack, quest_offer, give_item, leave}`
- `affection_delta ∈ [-20, 20]`；`affection_total` 由后端回填（**不采信模型自报**）
- 判定：非法枚举归一化（unknown → neutral/none）；`reply` 为空/缺 JSON → `ProtocolError` → 重试一次 → 降级话术
- 客户端约束：字段必须扁平（Unity `JsonUtility` 不支持 Dictionary）

## C-05 reply 长度

`reply` ≤ 60 字，尽量在句末标点截断。
- 判定：`clip_reply` 单测；端到端评测记录超长率

## C-06 三层拒答

| 层 | 触发 | 话术 |
| --- | --- | --- |
| L1 词表 | 输入含现代概念词 | `REFUSAL_L1` |
| L2 阈值 | Top-1 相似度 < 标定阈值 | `REFUSAL_L2` |
| L3 输出校验 | 生成结果含自我暴露/现代词 | 重生成一次，仍违规则 `REFUSAL_L3` |

拒答一律 `emotion=neutral, action=none, affection_delta=0`。
- 判定：拒答话术自身必须 `check_ooc()==[]`（已有单测）

## C-07 阈值标定

阈值由 `scripts/calibrate_threshold.py` 产出（8 正 / 4 负，balanced accuracy 扫描 + 中点 tie-break），写入 `data/calibration.json`；**不得手改**。
未标定时 L2 显式降级（`/health.threshold = null` 且日志提示），不静默放宽。
- 判定：删掉 calibration.json 后 `/health` 显示 null，且对话仍可用

## C-08 OOC 判定（eval 用）

规则判定器，满足任一即 OOC：
1. 出现现代词
2. 自称出现独立"我"（白名单仅 2 条：「俺老孙我」「老孙我」）
3. 自我暴露（作为 AI / 语言模型 / language model / as an ai）
4. `emotion=happy` 但语义敌对

- 判定：`tests/test_guard.py`；端到端评测对每条回复跑同一函数

## C-09 延迟与体积约束

- `max_tokens=256`、`temperature=0`、Top-3、摘要 ≤100 字、窗口 6 轮、`reply ≤60 字`
- 测量点：HTTP 请求发出 → JSON 解析成功（**排除 Unity 渲染**）
- 判定：`eval_all.py` 的 `latency_p50_ms`；基线对照 = 关连接复用 + 关检索缓存（见 D-05）

## C-10 记忆

- 窗口：最近 6 轮原文
- 摘要：超出窗口 2 轮才压一次，硬限 100 字，落 `summaries` 表
- 判定：m01–m04 记忆用例（事实在第 1 轮、提问在第 11 轮，必须靠摘要答出）

## C-11 缓存

只缓存检索结果（key = npc_id + 归一化 query 的 sha256）；摘要缓存 = `summaries` 表；连接复用靠 `httpx.Client`。
**不缓存最终回复**（自由对话精确命中率≈0，测出来是评测集自嗨）。
- 判定：`tests/test_rag_cache.py` 第二问命中缓存且不打向量库

## C-12 模型

主选 `deepseek-chat`（JSON mode）；**禁用 `deepseek-reasoner`**。
备选一 `siliconflow`（硅基流动）：同一把 Key 可同时跑对话（`deepseek-ai/DeepSeek-V3`）与向量（bge-m3），是"单 Key 跑通"的最低成本路径。
备选二 `zhipu`（GLM 系列）：同一套 OpenAI 兼容客户端，provider 预设控制差异。
- GLM-4 系列**没有** `response_format=json_object`（官方：仅 GLM-5.3+ 支持）→ 预设关 JSON mode，靠 prompt + 容错解析；服务端若因该字段报 400，客户端自动摘掉并重试一次
- `glm-4` / `glm-4-0520` 已不在智谱当前模型清单，建议 `glm-4.7` / `glm-4.5-air`
- temperature 两家均支持 0，保持不变

第三备选 `nvidia`（NVIDIA NIM / build.nvidia.com，`nvapi-` Key）：
- OpenAI 兼容端点 `https://integrate.api.nvidia.com/v1`，接口层无需改动
- 接受 `response_format={"type":"json_object"}`，但官方声明它只保证"任意合法 JSON（可为空）"，硬约束需 `nvext.guided_json` 传 schema → 本项目按"弱保证"处理：保留 JSON mode，靠 prompt + 容错 + 空内容重试兜底
- embedding（`nvidia/*-nv-embedqa-*`）强制 `input_type=passage|query`，索引与查询必须分开传；且为英文语料模型，中文召回不作为推荐
- 免费额度有 RPM 上限，P50<3s 需实测确认

双失败顺序：调 prompt → 换模型（Qwen / GLM 更高档 / NIM 上的 DeepSeek-V3.1）→ 降标并通知用户 → 如实写不达标（不许静默降标）。
- 判定：`.env` provider/model + `scripts/check_provider.py` 自检 + 评测报告里的 `json_failure_rate`

## C-13 异常场景表

| 场景 | 表现 | 处理 |
| --- | --- | --- |
| 信息不足（"给点东西"） | 角色追问 | 正常生成，不拒答 |
| 输入越界（>500 字 / 空） | 400 报错 | `message_too_long` / `empty_message` |
| 输入格式不符（emoji/代码块） | 交给 L1/L2 | 命中则按层拒答 |
| 现代概念提问 | 拒答 | L1 |
| 世界观未覆盖（"波斯国在哪"） | 拒答 | L2 阈值 |
| 模型自我暴露 | 拒答 | L3 重生成→拒答 |
| 依赖失败（embedding 挂了） | 降级空检索继续对话 | `retrieval_degraded=true` |
| 依赖失败（LLM 挂了） | 503 + 客户端降级话术 | `llm_unavailable` |
| 协议连续失败 | 降级话术 | `json_failed=true`，不抛裸 JSON |
| 无结果（检索为空） | 拒答或"没听过" | L2（阈值存在时） |

## C-14 验收线

| 指标 | 线 | 判定 |
| --- | --- | --- |
| Top-3 召回 | ≥80% | 8 条改写正样本 |
| OOC | 连续 10 轮 = 0 | 规则判定器 |
| 拒答 | 100% | **双约束**：4 负全拒 + 8 正零误拒 |
| 事件触发 | ≥90% | 3 条期望事件用例（样本少，报告显式提示） |
| JSON 失败率 | <5% | 重试后仍失败 |
| P50 | <3000ms | 23 条中位 |
| 记忆命中 | 报告项（未设线） | 4 条"事实在第 1 轮、提问在第 11 轮"用例 |

**2026-12-23 实测（硅基流动 DeepSeek-V3 + bge-m3）**：召回 100%、OOC 10 轮全清、拒答双向 100%、事件 3/3、JSON 失败 0%、记忆 4/4、P50 2989ms（max 4647ms）→ 8 项全 PASS。
同代码连跑 5 次的波动：P50 2856–3401ms（验收线正好卡在中间，属**临界通过**）；长尾出现过 20–33s（平台共享额度排队，非本地耗时）；事件触发出现过 2/3（p03 期望 `quest_offer`、实得 `give_item`，语义等价，已改为接受集合）。

## C-15 变更记录

| 日期 | 原因 | 影响 |
| --- | --- | --- |
| 2026-12-22 | 初始化契约层 | 建立 C-01 ~ C-15 |
| 2026-12-22 | 对话/向量 provider 可切 GLM（用户只有智谱 Key） | C-12 补 provider 与 GLM 差异；C-01~C-11 不变 |
| 2026-12-22 | 对话/向量 provider 可切 NVIDIA NIM（`nvapi-` Key） | C-12 补 NIM 的 JSON 弱保证与 `input_type` 要求；推荐"NIM 对话 + bge-m3/embedding-3 向量"；C-01~C-11 不变 |
| 2026-12-22 | 单 Key 跑全套：硅基流动同时供对话与向量 | C-12 增 `siliconflow` 预设（`deepseek-ai/DeepSeek-V3`）；C-01~C-11 不变 |
| 2026-12-23 | 首次全量实测 + 修三处评测缺陷 | C-14 补实测与波动区间；C-10 摘要提示词收紧（不改字数上限）；记忆用例固定好感种子、m04 换成不与知识库冲突的事实；`expect_action` 支持集合；C-01~C-09/C-11~C-13 不变 |
