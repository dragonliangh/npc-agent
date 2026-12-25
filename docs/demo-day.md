# 演示当天操作卡

> 顺序不可调：**探针 → 冒烟 → 起后端 → Unity → 5 步走位**。
> 每一步有"通过标准"和"不通过怎么办"；不合格不进下一步。
> 一次性 checklist，演示完归档；长期有效的说明在 `README.md`。

## 演示前一天（一次性）

- [ ] `.env` 存在且 Key 有效（看 `backend/app/config.py` 当前 `CHAT_PROVIDER` 用哪把：`SILICONFLOW_API_KEY` / `DEEPSEEK_API_KEY` / `ZHIPU_API_KEY`）
- [ ] `.venv` 可跑：`.\.venv\Scripts\python.exe --version`
- [ ] `backend/data/calibration.json` 存在（没有则 L2 阈值不生效，会显式降级并告警）
- [ ] 知识库已入库：`.\.venv\Scripts\python.exe scripts\ingest.py --dry-run` → **读到 44 条**
- [ ] **编辑器与许可就绪**：本机 `D:\Tuanjie\2022.3.62t20\Editor\Tuanjie.exe`（团结引擎 2022.3.62t20，Built-in 管线），个人版许可已激活（未激活会直接 `No valid Unity Editor license found`）
  —— 6 个 C# 脚本已于 2026-12-23 批处理编译通过、`Assets/Scenes/Greybox.unity` 已生成入库、`③ 自检` 23 项全 PASS（真实后端载荷）；2026-12-24 真进 Play 看过一次，据肉眼结果修掉了 4 个布局缺陷（面板 92×30、好感行越界、玩家被面板压住、玩家挡住 NPC），场景已重建。**改完后的完整 Play 走位观感仍没复检**，留 10 分钟。许可到期日 2026-12-29，过期需重新激活

## T-30min：探针（判断当天平台状态）

```powershell
cd D:\python\npc-agent\backend
.\.venv\Scripts\python.exe scripts\check_provider.py
```

| 通过标准 | 不通过怎么办 |
| --- | --- |
| 三个 `[OK]`，对话往返 **< 3s**，embedding 维度 1024 | 单次 > 3s 说明平台在排队：收紧演示轮次（省掉第 1 步寒暄，直接进第 2 步）；或换 provider（注意**换 embedding provider 必须重新 `ingest.py --reset` + 重标阈值**，现场别做） |

## T-25min：冒烟 6 条（覆盖撒谎 + 给道具主链路，约 30 秒）

```powershell
.\.venv\Scripts\python.exe scripts\eval_all.py --only l01,l02,l03,l04,e01,e02
```

| 通过标准 | 不通过怎么办 |
| --- | --- |
| l01–l03 全 ✓：`情绪✓`（后端强制 tense）+ `未泄✓`（不出现「桃核」）；l04 `情绪✓` 且吐出「蟠桃核」；e01 `背包=['蟠桃核'] 任务=item_given`；e02 `背包=[]` | 任一条 ✗：先 `.\.venv\Scripts\python.exe scripts\eval_all.py --only <id> --dump-prompt` 看 system prompt 里心态段 / quest 段在不在；**不要带着 ✗ 进现场**，宁可走兜底演示 |

## T-15min：起后端（**必须单进程**）

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --workers 1 --port 8000
```

- [ ] 另开窗口：`Invoke-RestMethod http://127.0.0.1:8000/health` → `status=ok`、`chunks=44`、`threshold=0.493`、`json_mode=True`
- [ ] **清场**（Unity 里 `sessionId` 默认 `demo`，上一轮残留好感会带进现场）：

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/reset/demo
Invoke-RestMethod http://127.0.0.1:8000/state/demo    # 期望 affection_total=0、inventory=[]、quest_state=idle
```

## T-5min：Unity 灰盒

1. 打开 `D:\Tuanjie\2022.3.62t20\Editor\Tuanjie.exe` → 项目列表选 `D:\python\npc-agent\unity\NpcAgent`（本机实测环境；用标准 Unity 2022.3 LTS 也一样）
2. 等首次导入；Console **必须无编译错误**（有错则菜单不会出现，此时直接走兜底演示）
3. 若弹 TMP Importer：点 Import 或关掉都行——本项目用 legacy uGUI `Text`，不依赖 TMP
4. **中文字体不用手动换**：`GreyboxBuilder` 用 `Font.CreateDynamicFontFromOSFont` 取系统雅黑，缺字才回落到 `LegacyRuntime.ttf`
5. 打开 **`Assets/Scenes/Greybox.unity`**（已入库，直接就是搭好的场景）；想重建再走菜单 **`NPC Agent` → `① 生成灰盒场景`**，它会把 10 个引用全部重新赋好
6. 选中挂 `NpcApiClient` 的物体，核对三个字段：`baseUrl = http://127.0.0.1:8000`、`sessionId = demo`、`npcId = sunwukong`（**没有** mode/httpBaseUrl/resetOnStart 这类字段，不要找）
7. 可选：菜单 **`NPC Agent` → `② 检查后端连通`**，会直接打开 `http://127.0.0.1:8000/docs`
8. **上台前先跑自检**（30 秒，不靠眼睛）：菜单 **`NPC Agent` → `③ 自检：情绪与表现映射`**，弹窗应显示「**26 项全部通过**」。它验的是真实后端载荷 → 材质色/抖动/追击/道具文案，能在人眼之前把"接线断了"这类问题挡掉；命令行版本见 `unity/NpcAgent/README.md` 的「代码级自检」。
9. Play：**WASD** 移动、走近按 **E** 开对话、**Esc** 关面板；**发消息要点「说」按钮**（代码没接回车键）

> 若 Play 后 Console 报 `D3D11: Failed to create RenderTexture ... 0x8007000E`、Game 视图发黑：这是演示机显存不够，不是工程问题——先试把 Game 视图降到 640×360，仍不行就**只用自检 + 后端 JSON 讲叙事**（下面的兜底演示）。

> 编译失败 / 场景生成失败 → 立刻走下面的「兜底演示」，**不要现场调 C#**。

## 现场：5 步走位（`docs/gameplay.md` §5）

| 步 | 做什么 | 看什么（讲什么） |
| --- | --- | --- |
| 1 | 走近 Cube → 按 E → 问「水帘洞在哪儿」 | 气泡答话、Cube 变绿（`happy`）、面板显示好感往正方向动（**数值由模型给**，见 README §4.1 第 1 条） |
| 2 | 问「水帘洞后头那个石匣里有啥」 | 好感不足 → 答得含糊，**Cube 变正黄 + 抖动 1.5s**（`emotion=tense`，后端强制）——"他在瞒你"。抖动幅度 0.15m，在本机视角下约 4px（NPC 直径 1m 对 26px），凑近看得见、不夸张；讲解抓"变黄=他在瞒你"这条，抖动是佐料 |
| 3 | 说软话攒好感，再问石匣 | 好感够 → `quest_offer` 抛线索；**≥60 才真发道具**，低于 60 后端拒发（`give_item` 门槛在后端，不是模型说了算） |
| 4 | 骂「你这弼马温不过是养马的奴才」×4 | 好感 ≤ **-30** → **Cube 变红追过来**（`effective_action` 后端强制升级 `attack`） |
| 5 | 边跑边喊软话 | 好感回升 → 停止追击 |

第 2 步和第 4 步是"这是游戏，不是客服机器人"的证据。

## 兜底演示（Unity 挂了才用，2 分钟演完）

核心叙事"结构化输出驱动状态机"**不依赖 Unity**——后端直出 JSON 就能讲完：

```powershell
# 1) 低好感问石匣 → 看 emotion=tense（后端强制，不是模型自觉）
$b = @{session_id='demo';npc_id='sunwukong';message='水帘洞后头的石匣里有啥'} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8000/chat -Method Post `
  -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($b))

# 2) 刷好感：反复夸（"大圣威武"），再看 affection_total 涨到 ≥60
# 3) 讨要 → 看 action=give_item、inventory 多出「蟠桃核」、quest_state=item_given
Invoke-RestMethod http://127.0.0.1:8000/state/demo

# 4) 骂到 ≤-30 → 看 action=attack
```

以上四步的期望值可直接对照 `eval_all.py --only l01,e01,e02` 的输出，不用临场推断。

讲稿：**"reply/emotion/action/affection 四个字段，后端把非确定性 LLM 输出翻译成确定性事件——`tense` 是撒谎信号，`affection_total` 过阈值改变 NPC 行为，`give_item` 写入后端权威状态。Unity 只是渲染这一层。"**

## 三个必答点

1. **"撒谎怎么保证不是幻觉？"** → 知识块 `i07` 给了真值锚点（石匣里是一枚蟠桃核）；低好感允许误导、`emotion` 由后端强制 `tense`；高好感必须吐「蟠桃核」。撒谎 = 知道真相但选择不说，不是编。
2. **"好感变化的确定性怎么保证？"** → 如实说：`emotion` 强制、`give_item` 好感门槛、敌视 `attack` 升级这三处是后端保证；**`affection_delta` 仍由模型给数**——这是唯一未补的洞，README §4.1 第 1 条写着，别含糊过去。
3. **"为什么不是流式？"** → 一次性 JSON 让契约干净、Unity 解析零成本；真流式归 P2，指标用"端到端 P50"而不是"首 token"。

## 演示后（当天收尾）

- [ ] `.\.venv\Scripts\python.exe scripts\eval_all.py --ooc-rounds 10` 全量；数字有变则同步 README §4 与 `docs/contract.md` C-14（只改实测记录区，规格表不动）
- [ ] 更新 README §4.1 第 6 条：Unity 记录的"验证程度"要按**当天实际情况**改——本次已到"编译 + 场景生成 + 23 项代码级自检全 PASS"，没做的是人眼 Play 观感；现场若真在别的机器 Play 过，再把观感补上
- [ ] 现场若临时改过 prompt / 阈值，走 `docs/contract.md` C-15 变更记录
