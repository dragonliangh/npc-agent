// 一键生成灰盒场景：Plane + 玩家 Capsule + NPC Capsule + 相机 + uGUI 对话面板 + 世界空间气泡。
//
// 为什么用脚本而不是手搭：手工搭 20+ 个 GameObject 再拖 12 个引用，既慢又容易漏；
// 场景生成本身是可复现的工程产物，应该进版本库、可被重跑。
//
// 用法：
//   1) Unity 打开本工程（首次打开会自动生成一次）
//   2) 菜单 NPC Agent → ① 生成灰盒场景（可随时重跑覆盖）
//   3) 命令行（CI/无界面）：Unity.exe -batchmode -quit -projectPath <路径> -executeMethod NpcAgent.EditorTools.GreyboxBuilder.BuildForBatch
//
// 约束：不使用 URP。NPC 换色依赖 Standard shader 的 material.color，
//       用 URP 模板建工程会变成粉色且换色失效，见 unity/NpcAgent/README.md。
#if UNITY_EDITOR
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.SceneManagement;
using UnityEngine.UI;

namespace NpcAgent.EditorTools
{
    public static class GreyboxBuilder
    {
        const string SceneDir = "Assets/Scenes";
        const string ScenePath = "Assets/Scenes/Greybox.unity";

        [MenuItem("NPC Agent/① 生成灰盒场景")]
        public static void BuildMenu()
        {
            if (!EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            Build();
        }

        [MenuItem("NPC Agent/② 检查后端连通")]
        public static void CheckBackend()
        {
            var client = Object.FindObjectOfType<NpcApiClient>();
            string url = client != null ? client.baseUrl : "http://127.0.0.1:8000";
            Application.OpenURL(url + "/docs");
            Debug.Log($"[NPC] 已在浏览器打开 {url}/docs，能打开就说明后端在跑；" +
                      "再确认 /health 里的 chunks 不为 0、threshold 不为 null。");
        }

        /// <summary>首次打开工程自动生成一次；已存在则不动，避免覆盖用户手改。</summary>
        [InitializeOnLoadMethod]
        static void AutoBuildOnce()
        {
            if (Application.isBatchMode) return;
            if (File.Exists(ScenePath)) return;
            EditorApplication.delayCall += () =>
            {
                if (File.Exists(ScenePath)) return;
                Debug.Log("[NPC] 首次打开，自动生成灰盒场景…");
                Build();
            };
        }

        /// <summary>命令行入口。</summary>
        public static void BuildForBatch()
        {
            Build();
            EditorApplication.Exit(0);
        }

        static void Build()
        {
            ForceLegacyInputHandler();

            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

            BuildGround();
            var cam = BuildCamera();
            BuildLight();

            var npc = BuildNpc();
            var bubble = BuildBubble(npc.transform, cam);
            var player = BuildPlayer();
            var ui = BuildUi();
            var net = BuildNetwork();

            // ---- 引用接线：漏一个就是运行时空引用，所以集中在这里赋值 ----
            var npcCtrl = npc.GetComponent<NpcController>();
            npcCtrl.player = player.GetComponent<PlayerController>();
            npcCtrl.bubbleRoot = bubble;
            npcCtrl.bubbleText = bubble.GetComponentInChildren<Text>(true);

            var playerCtrl = player.GetComponent<PlayerController>();
            playerCtrl.npc = npcCtrl;
            playerCtrl.dialogueUI = ui.GetComponent<DialogueUI>();

            var dialogue = ui.GetComponent<DialogueUI>();
            dialogue.panel = ui.transform.Find("Panel").gameObject;
            dialogue.replyText = ui.transform.Find("Panel/Reply").GetComponent<Text>();
            dialogue.inputField = ui.transform.Find("Panel/Input").GetComponent<InputField>();
            dialogue.affectionText = ui.transform.Find("Panel/Affection").GetComponent<Text>();
            dialogue.sendButton = ui.transform.Find("Panel/Send").GetComponent<Button>();

            Debug.Log($"[NPC] 网络层 baseUrl = {net.GetComponent<NpcApiClient>().baseUrl}");

            Directory.CreateDirectory(SceneDir);
            EditorSceneManager.MarkSceneDirty(scene);
            if (!EditorSceneManager.SaveScene(scene, ScenePath))
            {
                Debug.LogError("[NPC] 场景保存失败");
                return;
            }

            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh();

            Debug.Log($"[NPC] 灰盒场景已生成：{ScenePath}。按 Play，WASD 走动，靠近猴子按 E 说话。");
        }

        // ------------------------------------------------------------------ 场景元素

        static void BuildGround()
        {
            var ground = GameObject.CreatePrimitive(PrimitiveType.Plane);
            ground.name = "Ground";
            ground.transform.localScale = new Vector3(4f, 1f, 4f);
            Paint(ground, new Color(0.28f, 0.32f, 0.26f));
        }

        static Camera BuildCamera()
        {
            var go = new GameObject("Main Camera");
            go.tag = "MainCamera";
            var cam = go.AddComponent<Camera>();
            go.AddComponent<AudioListener>();
            // 抬到 4.2m、退到 -11.5m，让位于 -5.5 的玩家胶囊落在屏幕 2/3 处，
            // 不会被底部对话面板压住（原 7m/-10m 俯角太陡，玩家整个人藏在面板后面）
            go.transform.position = new Vector3(0f, 4.2f, -11.5f);
            go.transform.LookAt(new Vector3(0f, 1.6f, -1.5f));
            cam.fieldOfView = 55f;
            cam.backgroundColor = new Color(0.55f, 0.68f, 0.82f);
            cam.clearFlags = CameraClearFlags.SolidColor;
            return cam;
        }

        static void BuildLight()
        {
            var go = new GameObject("Directional Light");
            var light = go.AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 1.1f;
            go.transform.rotation = Quaternion.Euler(50f, -30f, 0f);
        }

        static GameObject BuildPlayer()
        {
            var go = GameObject.CreatePrimitive(PrimitiveType.Capsule);
            go.name = "Player";
            go.tag = "Player";
            // 往左错开 1.8m：和 NPC 同在 x=0 时，第三人称视角下玩家胶囊正好把孙悟空整个挡住
            go.transform.position = new Vector3(-1.8f, 1.1f, -5.2f);
            Object.DestroyImmediate(go.GetComponent<CapsuleCollider>()); // 交给 CharacterController
            go.AddComponent<CharacterController>();
            go.AddComponent<PlayerController>();
            Paint(go, new Color(0.35f, 0.55f, 0.95f));
            return go;
        }

        static GameObject BuildNpc()
        {
            var go = GameObject.CreatePrimitive(PrimitiveType.Capsule);
            go.name = "SunWukong";
            go.transform.position = new Vector3(0f, 1f, 0f);
            Object.DestroyImmediate(go.GetComponent<CapsuleCollider>());
            go.AddComponent<NpcController>();
            Paint(go, new Color(0.62f, 0.42f, 0.22f));
            return go;
        }

        // 世界空间气泡：跟着 NPC 头顶，始终面向相机（NpcController.Update 里做朝向）
        static GameObject BuildBubble(Transform parent, Camera cam)
        {
            var root = new GameObject("Bubble", typeof(RectTransform), typeof(Canvas));
            var canvas = root.GetComponent<Canvas>();
            canvas.renderMode = RenderMode.WorldSpace;
            canvas.worldCamera = cam;
            root.transform.SetParent(parent, false);
            root.transform.localPosition = new Vector3(0f, 2.1f, 0f);
            root.transform.localRotation = Quaternion.identity;
            root.transform.localScale = new Vector3(0.01f, 0.01f, 0.01f);

            var rect = root.GetComponent<RectTransform>();
            // 世界空间气泡：localScale 0.01，所以 420x150 等于 4.2m x 1.5m，比 1.5m 高的猴子还宽一倍，
            // 挡脸。收到 3.0m x 1.2m，字体同步降到 24。
            rect.sizeDelta = new Vector2(300f, 120f);

            var bg = new GameObject("Bg", typeof(RectTransform), typeof(Image));
            bg.transform.SetParent(root.transform, false);
            Stretch(bg.GetComponent<RectTransform>());
            bg.GetComponent<Image>().color = new Color(1f, 1f, 1f, 0.92f);

            var textGo = new GameObject("Text", typeof(RectTransform), typeof(Text));
            textGo.transform.SetParent(root.transform, false);
            var textRect = textGo.GetComponent<RectTransform>();
            Stretch(textRect, 10f);
            var text = textGo.GetComponent<Text>();
            text.font = UiFont();
            text.fontSize = 24;
            text.color = new Color(0.1f, 0.1f, 0.1f);
            text.alignment = TextAnchor.MiddleCenter;
            text.horizontalOverflow = HorizontalWrapMode.Wrap;
            text.verticalOverflow = VerticalWrapMode.Overflow;

            root.SetActive(false);
            return root;
        }

        static GameObject BuildUi()
        {
            // EventSystem 是 uGUI 点击/输入的前提，漏了按钮就点不动
            if (Object.FindObjectOfType<EventSystem>() == null)
            {
                var es = new GameObject("EventSystem", typeof(EventSystem), typeof(StandaloneInputModule));
                es.transform.position = Vector3.zero;
            }

            var canvasGo = new GameObject("DialogueCanvas", typeof(Canvas), typeof(CanvasScaler), typeof(GraphicRaycaster));
            var canvas = canvasGo.GetComponent<Canvas>();
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            var scaler = canvasGo.GetComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(1280f, 720f);

            // DialogueUI 必须挂在 Canvas 底下：面板是它的子物体，
            // 反过来把面板挂在 Canvas 上、DialogueUI 放根节点，接线时 Find("Panel") 就找不到（曾 NRE 在此）
            var ui = new GameObject("DialogueUI", typeof(RectTransform));
            ui.transform.SetParent(canvasGo.transform, false);
            ui.AddComponent<DialogueUI>();
            // DialogueUI 这一层必须铺满 Canvas：否则它的 RectTransform 还是默认 100x100，
            // 下面 Panel 的 0.04~0.96 锚点就按 100px 算，面板会缩成 92x30 的一小块（人眼联调抓到）
            Stretch(ui.GetComponent<RectTransform>());

            var panel = new GameObject("Panel", typeof(RectTransform), typeof(Image));
            panel.transform.SetParent(ui.transform, false);
            var panelRect = panel.GetComponent<RectTransform>();
            // 只占底部 24%：再高就会把玩家胶囊一起盖住（原 0.34 时玩家整个藏在面板后）
            panelRect.anchorMin = new Vector2(0.04f, 0.03f);
            panelRect.anchorMax = new Vector2(0.96f, 0.27f);
            panelRect.offsetMin = Vector2.zero;
            panelRect.offsetMax = Vector2.zero;
            panel.GetComponent<Image>().color = new Color(0.06f, 0.07f, 0.10f, 0.88f);

            var reply = MakeText(panel.transform, "Reply", new Vector2(0.02f, 0.32f), new Vector2(0.98f, 0.76f),
                "按 E 与孙悟空说话", 30, TextAnchor.UpperLeft, Color.white);

            // 好感行单独占顶部一条，且 anchorMax.y 不能超过 1——写 1.02 会跑到面板外被裁掉（同一次人眼联调抓到）
            var affection = MakeText(panel.transform, "Affection", new Vector2(0.50f, 0.78f), new Vector2(0.98f, 0.98f),
                "好感：--", 24, TextAnchor.MiddleRight, new Color(0.85f, 0.85f, 0.55f));

            // 输入框：InputField 必须有 textComponent 与 placeholder
            var inputGo = new GameObject("Input", typeof(RectTransform), typeof(Image), typeof(InputField));
            inputGo.transform.SetParent(panel.transform, false);
            var inputRect = inputGo.GetComponent<RectTransform>();
            inputRect.anchorMin = new Vector2(0.02f, 0.06f);
            inputRect.anchorMax = new Vector2(0.82f, 0.30f);
            inputRect.offsetMin = Vector2.zero;
            inputRect.offsetMax = Vector2.zero;
            inputGo.GetComponent<Image>().color = new Color(1f, 1f, 1f, 0.95f);

            var inputText = MakeText(inputGo.transform, "Text", new Vector2(0.03f, 0f), new Vector2(0.98f, 1f),
                "", 26, TextAnchor.MiddleLeft, new Color(0.1f, 0.1f, 0.1f));
            inputText.supportRichText = false;

            var placeholder = MakeText(inputGo.transform, "Placeholder", new Vector2(0.03f, 0f), new Vector2(0.98f, 1f),
                "说点什么…", 26, TextAnchor.MiddleLeft, new Color(0.45f, 0.45f, 0.45f));

            var inputField = inputGo.GetComponent<InputField>();
            inputField.textComponent = inputText;
            inputField.placeholder = placeholder;
            inputField.lineType = InputField.LineType.SingleLine;

            // 发送按钮
            var sendGo = new GameObject("Send", typeof(RectTransform), typeof(Image), typeof(Button));
            sendGo.transform.SetParent(panel.transform, false);
            var sendRect = sendGo.GetComponent<RectTransform>();
            sendRect.anchorMin = new Vector2(0.84f, 0.06f);
            sendRect.anchorMax = new Vector2(0.98f, 0.30f);
            sendRect.offsetMin = Vector2.zero;
            sendRect.offsetMax = Vector2.zero;
            sendGo.GetComponent<Image>().color = new Color(0.95f, 0.72f, 0.25f);
            MakeText(sendGo.transform, "Label", Vector2.zero, Vector2.one, "说", 28, TextAnchor.MiddleCenter,
                new Color(0.12f, 0.10f, 0.05f));

            return ui;
        }

        static GameObject BuildNetwork()
        {
            var go = new GameObject("Network");
            go.AddComponent<NpcApiClient>();
            return go;
        }

        // ------------------------------------------------------------------ 小工具

        static Text MakeText(Transform parent, string name, Vector2 anchorMin, Vector2 anchorMax,
            string content, int size, TextAnchor align, Color color)
        {
            var go = new GameObject(name, typeof(RectTransform), typeof(Text));
            go.transform.SetParent(parent, false);
            var rect = go.GetComponent<RectTransform>();
            rect.anchorMin = anchorMin;
            rect.anchorMax = anchorMax;
            rect.offsetMin = Vector2.zero;
            rect.offsetMax = Vector2.zero;

            var text = go.GetComponent<Text>();
            text.font = UiFont();
            text.fontSize = size;
            text.alignment = align;
            text.color = color;
            text.text = content;
            text.horizontalOverflow = HorizontalWrapMode.Wrap;
            text.verticalOverflow = VerticalWrapMode.Overflow;
            return text;
        }

        static void Stretch(RectTransform rect, float padding = 0f)
        {
            rect.anchorMin = Vector2.zero;
            rect.anchorMax = Vector2.one;
            rect.offsetMin = new Vector2(padding, padding);
            rect.offsetMax = new Vector2(-padding, -padding);
        }

        static Font cachedFont;

        /// <summary>中文字体：优先系统雅黑，避免内置 Arial 中文变方块。</summary>
        static Font UiFont()
        {
            if (cachedFont != null) return cachedFont;
            try
            {
                cachedFont = Font.CreateDynamicFontFromOSFont(
                    new[] { "Microsoft YaHei", "SimHei", "PingFang SC", "Arial" }, 28);
            }
            catch
            {
                cachedFont = null;
            }
            if (cachedFont == null)
            {
                // 2022+ 内置字体改名；老版本是 Arial.ttf
                cachedFont = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
            }
            return cachedFont;
        }

        static void Paint(GameObject go, Color color)
        {
            var renderer = go.GetComponent<Renderer>();
            if (renderer == null) return;
            // 固定用 Standard：NPC 的换色走 material.color，URP 下无效
            var shader = Shader.Find("Standard") ?? Shader.Find("Diffuse");
            var mat = new Material(shader);
            mat.color = color;
            renderer.sharedMaterial = mat;
        }

        /// <summary>
        /// 把 Player Settings 的 Active Input Handling 设为 Input Manager (Old)。
        /// 代码用的是 Input.GetAxisRaw / Input.GetKeyDown，纯新输入系统会直接抛异常。
        /// </summary>
        static void ForceLegacyInputHandler()
        {
            var assets = AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/ProjectSettings.asset");
            if (assets == null || assets.Length == 0) return;
            var so = new SerializedObject(assets[0]);
            var prop = so.FindProperty("activeInputHandler");
            if (prop == null || prop.intValue == 0) return;
            prop.intValue = 0;
            so.ApplyModifiedProperties();
            Debug.Log("[NPC] 已把 Active Input Handling 切到 Input Manager (Old)");
        }
    }
}
#endif
