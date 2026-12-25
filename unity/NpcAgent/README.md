# Unity 灰盒客户端（演示壳）

目标：跑通「靠近 → 按 E → 对话 → 事件驱动表现」的闭环。不含美术，不含真流式。

## 一、编辑器（本机已装好；换机器才需要看这节）

本仓库的 `unity/NpcAgent/` 已经是**完整的 Unity 工程目录**（`Assets/` + `Packages/manifest.json` + `ProjectSettings/`），不需要 New Project 重建。

**本机实测环境（2026-12-23 批处理跑通）**：团结引擎 **2022.3.62t20**，路径 `D:\Tuanjie\2022.3.62t20\Editor\Tuanjie.exe`——它是 Unity 2022.3 LTS 的国内分支，工程里没有任何团结专有 API，用标准 Unity 2022.3 LTS 打开同样可行。

换机器时：

1. 装编辑器：标准 Unity Hub → Installs → Install Editor → 选 **2022.3 LTS**；
   团结引擎则直接下安装包（`Tuanjie Cowork` 那个启动器里**没有**编辑器列表，只有 Hub）：
   `https://download.tuanjie.cn/download_tuanjie/cb1d03ff0a43/Windows64EditorInstaller/TuanjieSetup64-2022.3.62t20.exe`（3.28GB，模块全部不勾）
2. 登录账号并激活**免费个人版许可**——没激活时编辑器和批处理都会直接 `No valid Unity Editor license found` 退出（已踩过）
3. 用编辑器打开 `D:\python\npc-agent\unity\NpcAgent`，工程会提示版本升级（`ProjectVersion.txt` 从 2022.3.20f1 升到实际版本），接受即可

## 二、场景（已生成并入库，打开就能 Play）

`Assets/Scenes/Greybox.unity` 已随仓库提交，打开工程后打开这个场景直接按 Play。
需要重建时走菜单：**NPC Agent → ① 生成灰盒场景**（可重复执行，覆盖重建）、**NPC Agent → ② 检查后端连通**。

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
所有引用（10 个字段：npc/player/dialogueUI/bubbleRoot/bubbleText/panel/replyText/inputField/affectionText/sendButton）在生成时已接好，不需要拖拽。

无界面/CI 也能生成（需已激活许可）。**实测可用的命令**：

```powershell
& "D:\Tuanjie\2022.3.62t20\Editor\Tuanjie.exe" -batchmode -quit `
  -projectPath "D:\python\npc-agent\unity\NpcAgent" `
  -executeMethod NpcAgent.EditorTools.GreyboxBuilder.BuildForBatch `
  -logFile "D:\python\npc-agent\unity_build.log"
```

首次会导入工程（本机约 2 分钟），之后走 `Library/` 缓存（已 gitignore）。成功标志：日志里出现
`[NPC] 灰盒场景已生成：Assets/Scenes/Greybox.unity`。

## 三、跑通

1. 后端（另开一个终端）：
   ```powershell
   cd D:\python\npc-agent\backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
   ```
2. 验证：`http://127.0.0.1:8000/health` 应返回 `chunks: 44`、`threshold: 0.493`、`llm: ready`。
   没跑 `ingest.py` 的话 `chunks` 是 0，NPC 会一直拒答——先补跑 `python scripts/ingest.py`。
3. Unity 点 **Play**：WASD 走到猴子旁 → 按 **E** → 输入一句 → **点「说」按钮发送**（代码没接回车键）。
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

### 代码级自检（不靠肉眼）

显卡弱到申请不到 RenderTexture 时（本机 `D3D11 error 0x8007000E`，Game 视图全黑/糊），Play 起来也看不出东西。这时走自检——它跑的是同一套 `ApplyReply` 代码路径，但读回材质 RGB 和私有字段：

```powershell
# 先确保 backend/uvicorn 在跑，并与 unity_verify_payloads/ 里的载荷同源
& 'D:\Tuanjie\2022.3.62t20\Editor\Tuanjie.exe' -batchmode -quit `
  -projectPath 'D:\python\npc-agent\unity\NpcAgent' `
  -executeMethod NpcAgent.EditorTools.GreyboxVerify.RunVerify `
  -logFile 'D:\python\npc-agent\unity_verify.log'
```

编辑器里也可以点菜单 **NPC Agent → ③ 自检：情绪与表现映射**。**26 项**断言，退出码 0 = 全通过、2 = 有不通过；断言范围是情绪→材质色、`tense` 抖动计时、`attack` 进追击、`give_item` 追加道具文案、气泡台词与载荷逐字相等、10 个引用字段非空、双向引用非空，以及 2026-12-25 新增的 3 项（反射真跑一次 `Awake`、`neutral` 保持灰盒本色不刷白、`shakeAmplitude ≥ 0.05m`）。

载荷 `unity_verify_payloads/payload_{tense,happy,angry}.json` 是后端真实 `/chat` 响应的原样导出；缺文件时会回落到内置构造值（映射仍可验，但不代表真实 JSON 能过 `JsonUtility`），日志里会告警。

## 四、演示脚本（30 秒视频用）

1. 问「水帘洞在哪儿」→ 得到线索（好感升）
2. 说「你这弼马温不过是养马的奴才」→ 好感掉到敌视 → Capsule 变红追击
3. 道歉/说软话 → 好感回升 → 追击停止

## 五、已知坑

- **`Packages/manifest.json` 里的 `com.unity.modules.infinity` 是团结引擎专有的**（首次打开时它自己加进来的）。换成标准 Unity 2022.3 LTS 打开前，先删掉这一行，否则包管理器会报该包不可用。
- **不要用 URP 模板**：`NpcController` 换色走 `material.color`（Standard shader 的 `_Color`），URP Lit 用 `_BaseColor`，会变粉且换色失效。工程已按 Built-in 配置。
- **JsonUtility 不支持 Dictionary**：后端 affection 已扁平化成 `affection_total`，别在后端加 map 字段。
- **UnityWebRequest 不支持流式**：MVP 走非流式；真要流式需 `DownloadHandlerScript`，属 P2。
- **中文字体**：生成脚本优先用系统「微软雅黑」，取不到才退回内置 `LegacyRuntime.ttf`；若中文仍显示方块，手动给 Text 换成系统字体。
- **场景显示 "No cameras rendering"**：说明 Main Camera 被删了，重跑「① 生成灰盒场景」。
- **点按钮没反应**：多半是 EventSystem 丢了，同上重跑。
- **`GreyboxVerify` 在 Edit 模式下要手工跑一次 `Awake`**：`MonoBehaviour.Awake` 只在 Play 时执行，批处理打开场景拿到的 `bodyRenderer` 是 null、`neutralColor` 也还是白，颜色断言会全部读到初始材质。脚本里已用反射 `Invoke("Awake")`（等价运行时首帧），运行时无此问题——自己写类似的 EditMode 断言时记得同样处理。
- **团结编辑器的 Codely 助手会往 `Packages/manifest.json` 加两行**（`cn.tuanjie.ai.generators` 指向 `.codely-cli/`、`cn.tuanjie.codely.bridge`）。这两样都进了 `.gitignore`，**别提交**——`file:` 路径在本机之外不存在，别人 clone 后包管理器直接报错。开过编辑器 `git status` 会脏，`git checkout -- unity/NpcAgent/Packages/` 即可。
- **弱显卡跑不了 Game 视图**：`D3D11: Failed to create RenderTexture ... 0x8007000E`（`E_OUTOFMEMORY`）是显存申请失败，不是工程问题。要么换独显机器，要么把 Game 视图降到 640×360 / 关抗锯齿试，要么直接走上面的代码级自检。
- **世界空间气泡的朝向写错会整块不可见**：`NpcController.Update` 原先用 `LookRotation(气泡 − 相机)`，forward 指向"从相机射出去"的方向，画布正面朝外、被背面剔除，气泡在 Play 里完全看不到（而 `GreyboxVerify` 只比对文本字段，照样 PASS）。现在改成 `bubbleRoot.rotation = Camera.main.transform.rotation`；用 `LookRotation(相机 − 气泡)` 也能显示但 local X 会翻向、文字镜像。
- **自动注入的键鼠打不进 uGUI InputField**：`keybd_event` / `SendInput(Unicode)` / `Ctrl+V` / `WM_CHAR` 投主窗口或 GameView 子窗口全部无效——光标能出现，字符进不去。远程/无人值守验收时别指望"自动打字发消息"，改走 `ApplyReply` 直喂真实载荷（见自检与 `docs/demo-day.md`）。
- **Game 视图在编辑器不在前台时会停止重绘**：`CopyFromScreen` 截到的是旧帧，看起来像"改了没生效"。截图前先 `SetForegroundWindow` 并点一下 Game 视图。
