# P0 收口摘要（项目意图与框架对齐）

> 结对开发约定 v1.2 的 P0 产物。此文档只做"目标 / 路径 / 框架 / 步骤"对齐，不含接口签名。

## 一、定位

游戏 AI NPC 对话系统。核心叙事：**结构化输出把非确定性 LLM 翻译成确定性游戏事件，驱动 Unity 状态机**。
次叙事：LLM 辅助 + 自动化校验 + 人工审核的内容生产管线。
一句话 hook：**会撒谎的 NPC，玩家要靠观察表情识破。**

## 二、框架与运行形态

| 项 | 结论 |
| --- | --- |
| 框架 | 分层内核 `backend/app/core/`（不依赖 FastAPI）+ 双壳（CLI 评测壳 + Unity 灰盒演示壳） |
| 运行形态 | HTTP 服务 + CLI + Unity 灰盒；Unity 非流式、不持状态 |
| 状态权威 | 后端 SQLite 唯一真相源（affection_total / quest_state / inventory） |
| 输出协议 | 一次性 JSON + 客户端打字机；真流式归 P2；指标用"端到端 P50" |
| 模型 | 对话 provider 可切：`deepseek`（默认，JSON mode）/ `zhipu`（GLM，无 json mode 靠 prompt）/ `nvidia`（NIM，JSON 为弱保证）；**禁 R1**；两条链可用同一把 GLM Key |
| 检索 | 向量 provider 可切：bge-m3（硅基流动）/ embedding-3（智谱）/ nv-embedqa（NVIDIA，英文语料，需区分 query/passage）+ Chroma 纯 CPU，Top-3；阈值由 `scripts/calibrate_threshold.py` 标定 |
| 拒答 | 三层：词表规则 → 检索阈值 → 输出后校验 |
| 记忆 | 滑动窗口（6 轮）+ 摘要（≤100 字） |
| 缓存 | 检索结果缓存 + 摘要落库 + 连接复用；语义缓存归 P2 |
| 内容 | 半自动三层管线，44 条知识块；措辞"LLM 辅助生成 + 自动化校验 + 人工审核" |
| 范围 | 单角色孙悟空，`npc_scope` 留多角色扩展；土地公移 P2 |

## 三、玩法闭环（重心修正：从"做严谨"转向"做好玩"）

| 机制 | 规则 |
| --- | --- |
| 好感分段 | `< -30 敌视`（追击）/ `-30~-1 冷淡`（敷衍、假信息）/ `0~29 平常`（诚实不主动）/ `30~59 友善`（抛线索）/ `>=60 亲密`（给道具） |
| 撒谎 | 好感 < 30 时 prompt 允许隐瞒/误导；emotion 必须给 `tense`，作为玩家的破绽 |
| 任务链 | 问「水帘洞后的石匣」→ 好感 ≥30 抛线索（quest_offer）→ 好感 ≥60 给「蟠桃核」（give_item） |
| 敌对 | 好感 ≤ -30 或骂到点上 → `action=attack`（后端规则强制升级，不靠模型自觉） |
| emotion 的玩法语义 | 不只是动画：`tense/fearful` = "他在瞒你"，玩家据此判断真假 |

## 四、步骤（里程碑）

0. 环境 ping 通（Unity 空场景 ↔ `/health`）— **只到 ping 通**，行为契约后置
1. 契约层 → `docs/contract.md`
2. 设计层 → `docs/design.md`
3. 内容管线（44 条知识块 + 31 条测试集）
4. 运行时（角色卡 + 检索 + 记忆 + 协议 + 拒答 + 状态）
5. Unity 玩法闭环（对话 / 气泡 / 变红追击 / 好感面板）
6. 评测（召回 / OOC / 拒答 / 事件 / JSON / 延迟）
7. 交付包装（README + 30 秒演示视频）

## 五、红线

不改数据契约字段 · 不引 LangChain · 不把裸 JSON 抛给 Unity · 不跳内容底稿 · 不硬编码 Key · 不写"全自动" · 不写"流式/首 token"（MVP 期）· 不为工程完备性牺牲玩法闭环。

## 六、与原始清单的三处偏差（需知悉）

1. **测试集 20 → 23 条**：保留 8/4/4/4 基线，另加 3 条"玩法事件用例"。原因：事件触发率若没有样本，指标不可算。
2. **阈值不预设 0.35**：改为标定脚本产出，`calibration.json` 未生成时拒答第二层显式降级（日志与 `/health` 可见），不静默放宽。
3. **Unity 工程骨架已入库**：`unity/NpcAgent/` 是可直接打开的工程（`Packages/manifest.json` + `ProjectSettings/ProjectVersion.txt`），`Assets/Editor/GreyboxBuilder.cs` 一键/首次打开自动生成灰盒场景，不提交 `Library/`、`Temp/`、`*.csproj`。**但本机没装 Unity，脚本从未编译验证过**，这是当前最大未验证项。
4. **测试集再扩到 31 条**（2026-12-23）：20 基线 + 3 事件动作 + 4 撒谎 + 2 意图 + 2 状态机事件。原因：一句话卖点"会撒谎的 NPC"此前**一条用例都没覆盖**；且 E6 曾用 `action` 枚举冒充 `inventory` 变化（假阳性），现改为只看后端状态。
