# Unity 灰盒客户端（演示壳）

目标：**两天内**跑通「靠近 → 按 E → 对话 → 事件驱动表现」的闭环。不含美术，不含真流式。

## 一、建工程（约 10 分钟）

1. Unity Hub → New Project → **3D (Built-in)**，版本 2022.3 LTS，路径指向 `unity/`，工程名 `NpcAgent`（若目录已存在，直接用 Add 打开本目录）。
2. 把 `Assets/Scripts/*.cs` 拷进工程（本仓库已是目标目录，直接打开即可）。

## 二、搭场景（约 20 分钟）

层级结构建议：

```
Main Camera
Directional Light
Plane              (地面，Scale 3,1,3)
Player             Capsule，挂 CharacterController + PlayerController
  └ Camera 可留主相机跟随
NPC                Cube，挂 NpcController
  └ BubbleCanvas   Canvas(Render Mode: World Space)，Scale 0.01
      └ BubbleText Text（字体用 LegacyRuntime.ttf，颜色黑，宽 300 高 120）
UI                 Canvas(Screen Space Overlay)
  └ Panel          挂 DialogueUI 的 panel 字段
      ├ ReplyText  Text
      ├ AffectionText Text
      ├ InputField  InputField
      └ SendButton  Button
```

组件赋值：

| 组件 | 字段 | 指向 |
| --- | --- | --- |
| PlayerController | npc | NPC |
| PlayerController | dialogueUI | UI 上的 DialogueUI |
| NpcController | player | Player |
| NpcController | bubbleRoot / bubbleText | BubbleCanvas / BubbleText |
| DialogueUI | panel / inputField / replyText / affectionText / sendButton | 对应 UI 元素 |
| 新建空物体 ApiClient | NpcApiClient | baseUrl 默认 `http://127.0.0.1:8000` |

> 输入系统：默认 **Old Input Manager**（Project Settings → Player → Active Input Handling = Input Manager (Old)）。若工程启用了新 Input System，`Input.GetAxisRaw` 会报错，改回旧输入或自行替换。

## 三、跑通（约 20 分钟）

1. 后端：`cd backend && python -m uvicorn app.main:app --port 8000`
2. `GET http://127.0.0.1:8000/health` 应返回 `{"status":"ok","llm":"ready", ...}`
3. Unity 点 Play：WASD 走到 Cube 旁 → 按 **E** → 输入一句话 → 回车/点发送。
4. 预期表现：
   - 气泡出现 NPC 的话，逐字显示（打字机）
   - emotion 改变 Cube 颜色（angry 红 / happy 绿 / tense 黄抖动）
   - 好感度面板变化（后端权威值）
   - 好感跌破 -30 且 action=attack：Cube 变红追过来

## 四、演示脚本（30 秒视频用）

1. 问「水帘洞在哪儿」→ 得到线索（好感升）
2. 说「你这弼马温不过是养马的奴才」→ 好感掉到敌视 → Cube 变红追击
3. 道歉/说软话 → 好感回升 → 追击停止

## 五、已知坑

- **JsonUtility 不支持 Dictionary**：后端 affection 已扁平化成 `affection_total`，别在后端加 map 字段。
- **UnityWebRequest 不支持流式**：MVP 走非流式；真要流式需 `DownloadHandlerScript`，属 P2。
- **中文字体**：UI Text 默认 Arial 不含中文，需换成系统字体（如微软雅黑）或 TMP 中文字体资源。
