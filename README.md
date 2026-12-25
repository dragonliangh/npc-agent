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

演示前先跑一次探针（`check_provider.py` 会顺带报单次往返耗时）：**单次 > 3s 说明当天平台在排队**，就把演示轮次收紧——P50 距验收线只有约 170ms 余量，长尾能到 2 倍。

```bash
cd backend
copy .env.example .env          # 最少填一把 SILICONFLOW_API_KEY（见 2.0）

python -m pytest -q             # 53 条离线测试，不需要 Key
python scripts/check_provider.py        # 自检：Key / 模型名 / JSON 稳定性 / 向量维度
python cli.py health            # 看配置与索引状态
python scripts/ingest.py        # 知识块入库（需向量 Key）
python scripts/calibrate_threshold.py   # 标定拒答阈值 → data/calibration.json
python scripts/eval_rag.py      # Top-3 召回
python scripts/eval_all.py      # 端到端评测 → reports/eval_report.json

python -m uvicorn app.main:app --port 8000   # 起服务（Unity 连这个）
python cli.py chat              # 或直接用 CLI 聊
```

Unity：工程已就绪，`unity/NpcAgent/README.md`；灰盒场景已生成并入库（`Assets/Scenes/Greybox.unity`），打开工程直接 Play。Unity 侧已在**团结引擎 2022.3.62t20**（Unity 2022.3 LTS 的国内分支，Built-in 管线）上批处理编译通过。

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
3. 一把 Key 只适合"跑通 + 演示"。真要做 31 条端到端评测，免费额度会限流，延迟可能压不住 P50<3s；到那一步再考虑换回 DeepSeek 直连。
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
4. **免费额度有限流**：build.nvidia.com 的免费 credits 有 RPM 上限，端到端 31 条 + OOC 10 轮跑之前，先 `python scripts/check_provider.py` 看单次延迟；超 3s 就别指望 P50 达标。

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
  data/         characters / chunks(44 条) / tests(31 条) / calibration.json
  scripts/      ingest / calibrate_threshold / eval_rag / eval_all / check_provider
  tests/        53 条离线测试
unity/NpcAgent/Assets/Scripts/   5 个 C# 脚本 + 搭建说明
docs/           P0-summary / contract / design / gameplay
```

## 4. 验收线（全部已实测）

2026-12-23 实测环境：硅基流动单 Key，对话 `deepseek-ai/DeepSeek-V3`、向量 `BAAI/bge-m3`（1024 维），本机纯 CPU 检索。**31 条用例**（20 基线 + 3 事件动作 + 4 撒谎 + 2 意图 + 2 状态机）。

| 指标 | 验收线 | 判定方式 | 实测结果 |
| --- | --- | --- | --- |
| Top-3 召回 | ≥ 80% | 8 条口语改写正样本，命中任一前 3 即算 | **100%（8/8）** |
| 阈值标定 | — | 正/负样本 Top-1 相似度扫描取平衡点 | **0.493，TPR=100%、TNR=100%** |
| OOC 率 | 连续 10 轮 = 0 | 规则判定器（现代词/自称/自我暴露/情绪矛盾） | **0（10 轮全清）** |
| 拒答正确率 | 100% | **双约束**：4 条边界负样本全拒 + 全部正样本零误拒 | **双向 100%** |
| 记忆复述 | ≥ 75% | 事实在第 1 轮、提问在第 11 轮，只能靠摘要作答 | **100%（4/4）** |
| **撒谎机制** | ≥ 75% | 4 条：低/中好感（-10/-25/20）必须给 `tense` 破绽且**不吐真值**；高好感（45）必须吐真值且**不许给 tense** | **100%（4/4）** |
| 意图识别 | ≥ 90% | 2 条：夸赞 → 好感 +，轻慢 → 好感 −（只断方向） | **100%（2/2）** |
| **状态机事件（E6）** | 100% | **看后端状态而非模型自报**：好感 85 讨要蟠桃核 → `inventory` 真多出「蟠桃核」且 `quest_state=item_given`；好感 40 讨要 → 后端必须拒发 | **100%（2/2）** |
| 事件动作 | ≥ 90% | 3 条 provoke：`attack` / `quest_offer` / `give_item` 枚举对不对 | **100%（3/3）** |
| JSON 解析失败率 | < 5% | 重试一次后仍失败计数 | **0%（31/31 零失败）** |
| 端到端延迟 | P50 < 3s | HTTP 请求发出 → JSON 解析成功，排除 Unity 渲染 | **P50 2826ms（历史 2611–2766ms），max 5986ms**；另有一次全量出现单点 19.4s，为平台排队（见 4.1） |
| 无 API 错误 | 0 | 余额/限流/网络异常计数 | **0** |

**这一轮改掉的三处真问题（不是调参凑数）：**

1. **E6 之前是假阳性**。旧口径把"模型自报的 action 枚举"当事件，provoke 3 条根本不往 `inventory` 写东西——`event_hit_rate 1.0` 数的是动作字符串。现在 E6 只认后端状态（`inventory` 新增 / `quest_state` 迁移），并补了正反两条：好感 85 必须给、好感 40 必须不给。
2. **撒谎机制一条没测 → 补 4 条**，但补之前先修了缺真值的根：知识库里原本**没有**「石匣/蟠桃核」条目（43 条里只有水帘洞地形），撒谎没有可比对的真话。补 `i07`（水帘洞石匣 = 一枚蟠桃核）后重建索引（43 → 44 条，阈值 0.494 → 0.493），撒谎才有锚点可断言。
3. **`tense` 是破绽这个玩法前提之前只靠模型自觉**。实测 aff=45 说真话也给 `tense`（"你怎知俺的石匣"），玩家会被训练成"真话也不敢信"。现在加了后置规则：不许撒谎的好感段出现 `tense` → 降级 `neutral`（`protocol.trust_emotion_signal`，有单测），`tense` 只在允许撒谎的区间出现，信号单向可信。

**延迟：平台底噪实测 1.07s，剩下基本随输出长度线性涨。**

同一把 Key 发 12 token 的极简请求连测 3 次：1159 / 1071 / 1066ms——这就是排队 + 首包的地板。所以 `max_tokens` 256→180 其实**几乎没有收益**，因为实际只输出 60 多个 token；真正压得住的是回复字数：

| 回复上限 | P50 | max | 31 条质量 |
| --- | --- | --- | --- |
| 60 字 | 2950ms | 4719ms | 12 项全 PASS |
| **45 字（现默认）** | **2611–2826ms** | 4.5–6.0s（+ 单点 19.4s 排队） | 12 项全 PASS，回复读起来仍是"话短带痞气" |

`reply_max_chars` 之前是**死配置**（`protocol.parse` 一直用模块常量 60，改了也不生效），现已接通，可用 `NPC_REPLY_MAX_CHARS` / `NPC_MAX_TOKENS` 覆盖。验收线仍是 P50 < 3000ms，**没有偷偷放宽**。

**记忆从 25% 修到 100%，改的是三处真问题**：
1. 摘要提示词太松（"必须保留数字/物件"改成逐条列举 + 禁止改写）；
2. 摘要块在 prompt 里没有约束力（补成"以下是你亲口说过的事，回答必须一致，不得改口"）；`eval_all.py --dump-prompt m01` 可直接打印实际发给模型的消息，证据是摘要块里确实有"老桃树出世前一千年"；
3. 测试用例自己没控住变量：m04 的种子事实（石匣里的字条）与知识库（石匣=蟠桃核）冲突；m02/m04 默认好感 0 < 30，人设允许敷衍，测的根本不是记忆。改为固定好感 40、换成不冲突的"石床下压着金鳞"。

**不写"首 token"、不写"流式"**——MVP 没做，写了就是给自己挖坑。
上表数字全部来自 `reports/eval_report.json`，可复现：`python scripts/eval_all.py --ooc-rounds 10`（`--dump-prompt <id>` 可单独打印某条用例的 prompt）。

### 4.1 已知局限与实现注记

沿用同一条方法论：**后端能保证的进验收线，只能靠 prompt 的写在这里**。以下是仍靠软约束或尚未验证的地方，被问到如实说，不含糊。

1. **`affection_delta` 由模型给数，不是后端查表。** `emotion` 强制、`give_item` 好感门槛、敌视 `attack` 升级这三处已由后端保证；但 delta 仍是 LLM 输出的 −20~20。这是"结构化输出驱动确定性状态机"叙事里唯一没焊死的洞。改成查表会废掉现在这套 prompt 心态机制，属于设计决策，演示后单独定。
2. **撒谎轮好感可能跨过 30 阈值。** 上一轮 `aff<30` 被强制 `tense`，这一轮若 delta 把好感推到 ≥30，下一轮就不再强制——表现为"上一轮紧张、下一轮突然坦白"，中间没有平滑（例如把撒谎轮的 delta 置 0）。属玩法调优，未做。
3. **`tense` 是后端后置覆盖，不是模型自发。** `_generate` 里先 `trust_emotion_signal` 把"不许撒谎段"的误报收敛成 `neutral`，再对 `force_tense` 场景正向覆盖成 `tense`——两个动作互斥、顺序不能反（反了就是把该紧张的收敛掉了）。`docs/design.md` 的"信号可靠性"还停在"反向靠 prompt、正向靠统计"，代码已多一条硬保证；设计文档未同步（按约定本轮不动文档）。
4. **低好感轮的 `quest_offer` 是 prompt 软禁止**（`lie_block` 加了一句"本轮 action 只能用 none"），后端没有加好感门槛。若模型违反，会把 `quest_state` 从 `idle` 占位成 `clue_offered`。未观察到，列为观察项。
5. **话题词「桃核」是条件命中。** `SECRET_TOPIC_KEYWORDS` 为 石匣 / 石匣子 / 匣子 / 蟠桃核；另有一条兜底：「桃核」单独出现也算，但同句带 蟠桃园 / 蟠桃树 / 蟠桃会 / 桃树 / 园子 / 树上 / 开花 / 结果 时按"问果树"处理、不强制 `tense`。这是"换个说法绕不过后端"和"别让紧张变成噪音"的折中，本质是白名单，没覆盖的新说法会漏。
6. **Unity 侧已打通「编译 + 场景生成 + 表现层映射 + 完整 Play 人眼联调」。** 团结引擎 2022.3.62t20 上 `-batchmode` 跑通三件事：① 6 个脚本零编译错误、生成 `Assets/Scenes/Greybox.unity`、10 个引用字段文件 ID 全部非空；② 把后端**真实响应**（三条 `/chat` 结果导出成 `unity_verify_payloads/*.json`）喂给 `ApplyReply`，`Assets/Editor/GreyboxVerify.cs` 断言 26 项全 PASS（2026-12-25 由 23 项扩到 26 项，新增的 3 项管 neutral 本色与抖动幅度），退出码 0；③ UI 引用与双向引用全部非空。
   2026-12-24 真进编辑器 Play 看过一次，抓到 4 个只在人眼层面才暴露的缺陷（自检和编译都测不出来），均已改进 `GreyboxBuilder`：**`DialogueUI` 那层没铺满 Canvas**，导致 `Panel` 的 0.04–0.96 锚点按默认 100px 算、面板缩成 92×30 一小块；**好感行 `anchorMax.y = 1.02` 越界**，被裁在面板外；**相机 7m/-10m 俯角 + 面板占屏 34%**，玩家胶囊整个人藏在面板后面；**玩家与 NPC 同在 x=0**，第三人称下蓝胶囊把孙悟空挡死。改法：`ui` 拉伸至 Canvas、好感行收进 0.78–0.98、面板降到 24%、相机改 4.2m/-11.5m、出生点左移 1.8m、世界空间气泡从 4.2m 收窄到 3.0m。改完场景已重新生成、自检仍 23/23。
   2026-12-25 把最后一段 Play 走位跑完：WASD 走近 → 按 E 开面板 → 三条真实后端响应逐条喂进表现层，肉眼确认 **happy 变绿 / tense 变黄 / attack 变红并朝玩家追击**、**世界空间气泡弹出且文字不再镜像**、**面板 Reply 逐条显出、好感行同步为 `好感：10（+10）` 与 `-5（-5）`**。这一段顺手修掉一条真 bug：`NpcController.Update` 里气泡朝向写成 `LookRotation(气泡 − 相机)`，方向是背对相机，画布被背面剔除、气泡整块不可见（`GreyboxVerify` 只比对文本字段，测不到朝向）。
   **仍未修的观察项**：无。2026-12-25 收尾时把这两条按人眼联调发现的问题一并改掉了 —— ① 抖动原来每帧 `localPosition += sin(t*40)*0.01`，幅度 0.01m（11m 视距下不到 1px，肉眼看不出来），且累加不回位会缓慢漂移；改成 `shakeAmplitude = 0.15m`、每帧先撤回上一帧偏移再加新偏移（净位移为零、不漂移）、末尾 0.4s 收幅度，逐帧日志实测 x 在 −0.150~+0.150 之间来回、结束后精确回到 0.000，画面上约 4px（NPC 直径 1m 对应 26px）。② 进 Play 后 NPC 由灰盒棕色变白，是 `Awake` 里 `ApplyEmotion("neutral")` 落到 `default: Color.white`；改成 `Awake` 先记下材质本色存 `neutralColor`、neutral 分支回填它，Play 首帧即保持 `(0.62,0.42,0.22)`。`GreyboxVerify` 相应加 3 项断言（反射真跑一次 `Awake`、neutral 保持本色、抖动幅度 ≥0.05m），23 项 → **26 项全 PASS**。
7. **P50 看中位，不看单点。** 平台共享额度有排队长尾：本轮 max 5.99s，上一轮全量出现过单点 19.4s，都是排队不是代码变慢；验收线仍是 P50 < 3000ms，**没有放宽**。

## 5. 简历措辞（诚实版）

> 独立设计并实现游戏 AI NPC 系统：以角色卡 + 世界观 RAG 分层抑制 OOC，构建「LLM 辅助生成 + 自动化校验 + 人工审核」的内容生产管线（44 条结构化知识块）；设计 reply/emotion/action/affection 结构化协议，把对话映射为好感度与游戏事件，驱动 Unity 状态机（低好感撒谎、敌视追击、信任给道具）；实现滑动窗口 + 摘要的长期记忆与三层拒答，31 条测试集上 Top-3 召回 100%、连续 10 轮 OOC 0 次、撒谎/意图/状态机事件 100%、端到端 P50 2.8s。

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
- `docs/demo-day.md` — 演示当天操作卡（探针/冒烟/起服务/Unity/5 步走位/兜底演示），一次性 checklist
