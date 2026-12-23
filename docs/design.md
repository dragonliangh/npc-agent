# 设计层（草案：允许演进，演进必须走冲突上报）

## 一、模块划分

| 模块 | 职责 | 不做什么 |
| --- | --- | --- |
| `core/dialogue.py` | 编排：记忆→检索→prompt→LLM→解析→状态 | 不碰 HTTP、不碰具体模型 |
| `core/persona.py` | 角色卡 → system prompt | 不塞世界观细节 |
| `core/rag.py` | 检索接口 + Top-K 与相似度 | 不关心向量库实现 |
| `core/memory.py` | 窗口 + 摘要 + 落库 | 不决定 prompt 结构 |
| `core/protocol.py` | JSON 解析/校验/截断/兜底 | 不改状态 |
| `core/guard.py` | 三层拒答 + OOC 判定器 | 不生成文本 |
| `core/cache.py` | 检索结果缓存 | 不缓存回复 |
| `core/state.py` | 好感/任务/背包 + 敌视升级规则 | 不做表现 |
| `infra/*` | DeepSeek / bge-m3 / SQLite / Chroma | 不含业务判断 |
| `api/routes.py` | 参数校验 + 状态码 | 不含业务逻辑 |
| `wiring.py` | 装配（cli/HTTP/脚本共用） | — |

数据流：
`message → L1 → embed → cache/Chroma → L2 → memory.context → prompt → LLM(json) → parse → L3 → state.apply → result`

## 二、数据结构

- **Chunk**：`{chunk_id, category, title, text(≤120), npc_scope:["sunwukong"]}`；`npc_scope` 在 Chroma 里存逗号串（不支持数组过滤）
- **NpcReply**：`{reply, emotion, action, affection_delta, affection_total}`，frozen dataclass
- **WorldState**：`{session_id, npc_id, affection_total, quest_state, inventory}`
- **turns / summaries / retrieval_cache**：SQLite 三张表；`sessions` 存状态
- 选 SQLite：零部署、可离线断言、评测可复现；代价是无并发写扩展性（单玩家 demo 不需要）

## 三、四处取舍（D-01 ~ D-05）

### D-01 检索：纯向量（bge-m3 / embedding-3 二选一，nv-embedqa 仅备选）
- 原因：卖点是语义召回；embedding 走云端 API，本机零算力；阈值可标定
- provider：`siliconflow`（bge-m3，默认）/ `zhipu`（embedding-3，2048 维）——同一把 GLM Key 可跑全套
- 备选 `nvidia`（`nvidia/llama-3.2-nv-embedqa-1b-v2`）：接口兼容但**强制 `input_type=passage|query`**（索引/查询必须分开，用错大幅掉召回），且是英文语料模型，中文召回不占优 → 代码支持，但不作为中文知识库推荐
- 放弃：BM25 混合检索（字面命中更准，但要维护两路分数融合）→ P2
- 代价：换 embedding provider 必须重新 ingest（维度不同）；生僻专名可能弱于关键词，若测试集暴露再走混合

### D-02 状态：后端权威
- 原因：评测可离线断言"这句话说完好感应为 -5"，不用起客户端；Unity 无状态冲突
- 放弃：客户端持有状态（响应快，但双写打架、评测要跑引擎）
- 代价：每次对话多一次 SQLite 写（<1ms，可忽略）

### D-03 输出：一次性 JSON + 客户端打字机（不做真流式）
- 原因：契约干净；Unity `JsonUtility` 解析成本最低；灰盒两天能完
- 放弃：SSE + 增量 JSON（体感更真，但协议复杂一个量级，Unity 侧要手写 `DownloadHandlerScript`）
- 代价：首 token 指标不可用，简历只能写"端到端 P50"；打字机是表现层近似

### D-04 缓存：只缓存检索结果
- 原因：自由对话精确命中率≈0，缓存回复是自嗨；而 embedding + Top-K 是确定性产物，缓存省时省钱
- 放弃：语义缓存（命中率高，但必须带"复用是否正确"判定，否则是负资产）→ P2
- 代价：首 token 优化少了一条叙事，改为"精简 prompt + 连接复用 + 检索缓存"

### D-05 延迟基线定义
- 基线 = 禁连接复用 + 无检索缓存 + Top-5 + 角色卡全量注入
- 优化版 = 连接复用 + 检索缓存 + Top-3 + 角色卡精简 + 摘要 ≤100 字
- 原因：没有对照组，"从 X 到 Y"就是编的

## 四、被放弃的替代方案（连同代价）

| 方案 | 放弃原因 | 代价 |
| --- | --- | --- |
| 单独建"关键事实表" | 与摘要职责重叠，多一张表多一处不一致 | 摘要写得差就丢事实（用 m01–m04 用例兜住） |
| 用 LLM-as-judge 判 OOC | 成本 + 抖动，评测不可一键复现 | 规则判定器会漏"隐含出戏"（靠人工抽检补） |
| 知识块全自动生成 | 空泛/重复/矛盾会直接拖垮召回 | 半自动要人工过一遍（约 1 小时） |
| Unity 侧做流式 | 非平凡，会拖垮灰盒进度 | 演示体感略逊于真流式 |

## 五、阶段失败条件与退回目标

| 阶段 | 失败条件 | 退回 |
| --- | --- | --- |
| 内容管线 | 有效块 <40 / 召回 <80% | 回内容层补块、改措辞 |
| 运行时 | OOC >0 / 拒答误伤正样本 | 回 prompt 与阈值标定 |
| Unity 接入 | 联调 JSON 对不上 / 追击不触发 | 回契约层核对字段，不改协议 |
| 评测 | JSON 失败率 >8% 或 P50 >3.5s | 按 C-12 切 Plan B 或调 prompt |

## 六、已知风险

1. **自证循环**：测试集与知识块同一人写 → 已用"口语改写 + 字面重合度 <0.55"单测约束，但无法根除，面试要如实说
2. **撒谎机制的信号可靠性**：已从"只靠模型自觉"降为**部分硬保证**——不许撒谎的好感段里 `tense` 会被降级为 `neutral`（`protocol.trust_emotion_signal`），反向（该撒谎时必须给 `tense`）仍靠 prompt，评测 4/4 但属统计性保证
3. **Unity 工程骨架已入库**（`Assets/Editor/GreyboxBuilder.cs` 一键生成场景），但**从未在编辑器里编译验证**——本机没装 Unity，这是当前最大的未验证项
