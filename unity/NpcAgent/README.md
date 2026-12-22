# Unity 灰盒客户端（演示壳）

目标：跑通「靠近 → 按 E → 对话 → 事件驱动表现」的闭环。不含美术，不含真流式。

## 一、建工程（约 5 分钟，只需装一次 Unity）

本仓库的 `unity/NpcAgent/` 已经是**完整的 Unity 工程目录**（`Assets/` + `Packages/manifest.json` + `ProjectSettings/ProjectVersion.txt`），不需要 New Project 重建。

1. 装 Unity Hub（管理员 PowerShell）：
   ```powershell
   winget install --id Unity.UnityHub -e --accept-package-agreements --accept-source-agreements
   ```
2. 打开 Hub → 登录 Unity 账号（免费 Personal 许可，首次需在网页上确认）→ Installs → **Install Editor** → 选 **2022.3 LTS**。
   - 只勾 Windows Build Support 即可；**不要选 URP 模板**（见「已知坑」）。
3. Hub → Projects → **Add** → 选 `D:\python\npc-agent\unity\NpcAgent` → 打开。

> 版本不一致没关系：Hub 提示用别的版本打开，选 2022.3+ 任意版本即可，工程会自动升级。`ProjectVersion.txt` 只是记录用。

## 二、生成场景（约 10 秒，全自动）

打开工程后，编辑器首次加载会**自动生成** `Assets/Scenes/Greybox.unity`；
也可以在菜单里手动跑：

- **NPC Agent → ① 生成灰盒场景**（可重复执行，覆盖重建）
- **NPC Agent → ② 检查后端连通**（打开浏览器看 `/docs`）

生成的内容（`Assets/Editor/GreyboxBuilder.cs`）：

| 对象 | 内容 |
| --- | --- |
| Ground | Plane，Scale(4,1,4)，深绿 |
| Main Camera | 俯视角，Solid Color 天空蓝 |
| Directional Light | 平行光 |
| Player | Capsule + CharacterController + PlayerController，蓝 |
| SunWukong | Capsule + NpcController，棕；头顶世界空间 Canvas 气泡 |
| DialogueCanvas | Panel + Reply + Affection + InputField + Send 按钮，挂 DialogueUI |
| EventSystem | StandaloneInputModule（uGUI 点击必需） |
| Network | NpcApiClient，baseUrl = `http://127.0.0.1:8000` |

脚本还会顺手把 **Active Input Handling 切成 Input Manager (Old)**——代码用的是 `Input.GetAxisRaw`，纯新输入系统会直接抛异常。
所有引用（12 个字段）在生成时已接好，不需要拖拽。

无界面/CI 也能生成（需已激活许可）：

```powershell
& "C:\Program Files\Unity\Hub\Editor\2022.3.20f1\Editor\Unity.exe" -batchmode -quit `
  -projectPath "D:\python\npc-agent\unity\NpcAgent" `
  -executeMethod NpcAgent.EditorTools.GreyboxBuilder.BuildForBatch
```

## 三、跑通

1. 后端（另开一个终端）：
   ```powershell
   cd D:\python\npc-agent\backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
   ```
2. 验证：`http://127.0.0.1:8000/health` 应返回 `chunks: 43`、`threshold: 0.494`、`llm: ready`。
   没跑 `ingest.py` 的话 `chunks` 是 0，NPC 会一直拒答——先补跑 `python scripts/ingest.py`。
3. Unity 点 **Play**：WASD 走到猴子旁 → 按 **E** → 输入一句 → 回车。
4. 预期表现：
   - 气泡出现 NPC 台词，逐字显示（打字机）
   - emotion 改 Capsule 颜色（angry 红 / happy 绿 / tense 黄 + 抖动）
   - 好感度面板显示后端权威值，不是本地算的
   - 好感 ≤ -30 且 action=attack：Capsule 变红追过来，停在 1.8m

已实测的一次真实响应（PowerShell 直连 `/chat`，2026-12-23）：

```json
{"reply":"呔！水帘洞是老孙的地盘，你打听它作甚？","emotion":"tense","action":"none",
 "affection_delta":-10,"affection_total":-10,"retrieval_max_score":0.6478,"latency_ms":2932}
```

## 四、演示脚本（30 秒视频用）

1. 问「水帘洞在哪儿」→ 得到线索（好感升）
2. 说「你这弼马温不过是养马的奴才」→ 好感掉到敌视 → Capsule 变红追击
3. 道歉/说软话 → 好感回升 → 追击停止

## 五、已知坑

- **不要用 URP 模板**：`NpcController` 换色走 `material.color`（Standard shader 的 `_Color`），URP Lit 用 `_BaseColor`，会变粉且换色失效。工程已按 Built-in 配置。
- **JsonUtility 不支持 Dictionary**：后端 affection 已扁平化成 `affection_total`，别在后端加 map 字段。
- **UnityWebRequest 不支持流式**：MVP 走非流式；真要流式需 `DownloadHandlerScript`，属 P2。
- **中文字体**：生成脚本优先用系统「微软雅黑」，取不到才退回内置 `LegacyRuntime.ttf`；若中文仍显示方块，手动给 Text 换成系统字体。
- **场景显示 "No cameras rendering"**：说明 Main Camera 被删了，重跑「① 生成灰盒场景」。
- **点按钮没反应**：多半是 EventSystem 丢了，同上重跑。
