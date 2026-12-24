// 灰盒自检：把后端真实响应喂给表现层，断言写进材质的颜色与抖动计时。
//
// 为什么要有这个脚本：Game 视图的颜色只能靠肉眼看，而本机显卡连 880x391 的
// RenderTexture 都申请不到（D3D11 error 0x8007000E），肉眼验收在这台机器上做不了。
// 这里走的是同一套 ApplyReply 代码路径，但读回的是材质 RGB 和私有字段，可复现、可进 CI。
//
// 用法：
//   菜单 NPC Agent → ③ 自检：情绪与表现映射
//   命令行：Tuanjie.exe -batchmode -quit -projectPath <工程> `
//             -executeMethod NpcAgent.EditorTools.GreyboxVerify.RunVerify
// 载荷：读 D:\python\npc-agent\unity_verify_payloads\payload_{tense,happy,angry}.json
//       （由后端真实 /chat 响应导出；文件缺失时用内置构造值，仍能验映射）
#if UNITY_EDITOR
using System.IO;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace NpcAgent.EditorTools
{
    public static class GreyboxVerify
    {
        const string ScenePath = "Assets/Scenes/Greybox.unity";
        const string PayloadDir = "../../../unity_verify_payloads";

        static int fails;
        static int checks;

        [MenuItem("NPC Agent/③ 自检：情绪与表现映射")]
        public static void RunMenu()
        {
            Verify();
            EditorUtility.DisplayDialog(
                "NPC 灰盒自检",
                fails == 0 ? $"{checks} 项全部通过" : $"{checks} 项里有 {fails} 项不通过，详见 Console",
                "好");
        }

        /// <summary>命令行入口：0 = 全通过，2 = 有不通过。</summary>
        public static void RunVerify()
        {
            Verify();
            EditorApplication.Exit(fails == 0 ? 0 : 2);
        }

        static void Verify()
        {
            fails = 0;
            checks = 0;

            EditorSceneManager.OpenScene(ScenePath, OpenSceneMode.Single);

            var npc = Object.FindObjectOfType<NpcController>();
            var ui = Object.FindObjectOfType<DialogueUI>();
            var net = Object.FindObjectOfType<NpcApiClient>();
            var renderer = npc != null ? npc.GetComponent<Renderer>() : null;

            Check("场景里有 NpcController", npc != null);
            Check("场景里有 DialogueUI", ui != null);
            Check("场景里有 NpcApiClient", net != null);
            Check("NPC 有 Renderer（换色前提）", renderer != null);
            if (npc == null || ui == null || renderer == null) { Report(); return; }

            Check("baseUrl = http://127.0.0.1:8000", net != null && net.baseUrl == "http://127.0.0.1:8000");
            Check("sessionId = demo", net != null && net.sessionId == "demo");

            // 接线（生成脚本承诺「10 个引用全部赋好」，这里逐个数）
            Check("UI: panel", ui.panel != null);
            Check("UI: replyText", ui.replyText != null);
            Check("UI: inputField", ui.inputField != null);
            Check("UI: affectionText", ui.affectionText != null);
            Check("UI: sendButton", ui.sendButton != null);
            Check("NPC: bubbleRoot", npc.bubbleRoot != null);
            Check("NPC: bubbleText", npc.bubbleText != null);
            Check("玩家 ↔ NPC 双向引用", npc.player != null && npc.player.npc == npc);
            Check("玩家 ↔ UI 引用", npc.player != null && npc.player.dialogueUI == ui);

            // Edit 模式下 MonoBehaviour.Awake 不会执行，NpcController.bodyRenderer 仍是 null，
            // ApplyEmotion 会因为空引用保护直接跳过——颜色断言就永远读到初始材质。
            // 这里手动注入一次，等价于运行时 Awake 的那一句 GetComponent<Renderer>()。
            var bodyField = typeof(NpcController).GetField("bodyRenderer", BindingFlags.NonPublic | BindingFlags.Instance);
            if (bodyField != null && bodyField.GetValue(npc) == null)
            {
                bodyField.SetValue(npc, renderer);
                Debug.Log("[VERIFY] Edit 模式下 Awake 未执行，已手动注入 bodyRenderer（等价运行时行为）");
            }

            // Edit 模式不能起协程：先把 bubbleRoot 摘掉（ShowBubble 遇到 null 只写文字，不 StartCoroutine），
            // 验完再装回去。
            var realBubbleRoot = npc.bubbleRoot;
            npc.bubbleRoot = null;

            var tense = Load("payload_tense", "tense", "none");
            var happy = Load("payload_happy", "happy", "none");
            var angry = Load("payload_angry", "angry", "attack");

            Debug.Log($"[VERIFY] 载荷 tense: emotion={tense.emotion} action={tense.action} reply={tense.reply}");

            npc.ApplyReply(tense);
            ExpectColor("真实后端响应(tense) → 材质正黄", renderer, new Color(1f, 0.92f, 0.016f));
            Check("tense → 抖动计时 > 0（1.5s）", ShakeTime(npc) > 0f);
            Check("tense → 气泡写入了台词", npc.bubbleText.text == tense.reply);

            npc.ApplyReply(happy);
            ExpectColor("happy → 材质绿", renderer, new Color(0.45f, 0.95f, 0.5f));
            Check("happy → 不追击", !IsHostile(npc));

            npc.ApplyReply(angry);
            ExpectColor("真实后端响应(angry) → 材质红", renderer, new Color(0.95f, 0.25f, 0.2f));
            Check("attack → 进入追击状态", IsHostile(npc));

            var give = new ChatResponse { reply = "拿去，莫要外传。", emotion = "happy", action = "give_item" };
            npc.ApplyReply(give);
            Check("give_item → 气泡追加「你得到：蟠桃核」",
                  npc.bubbleText.text != null && npc.bubbleText.text.Contains("你得到：蟠桃核"));

            npc.bubbleRoot = realBubbleRoot;   // 还原场景引用，避免污染打开的场景
            Report();
        }

        static void Report()
        {
            if (fails == 0) Debug.Log($"[VERIFY] ALL PASS ({checks} 项)");
            else Debug.LogError($"[VERIFY] FAILED {fails}/{checks} 项");
        }

        static ChatResponse Load(string name, string fallbackEmotion, string fallbackAction)
        {
            var path = Path.GetFullPath(Path.Combine(Application.dataPath, PayloadDir, name + ".json"));
            if (File.Exists(path))
            {
                var resp = JsonUtility.FromJson<ChatResponse>(File.ReadAllText(path, System.Text.Encoding.UTF8));
                if (resp != null && !string.IsNullOrEmpty(resp.reply))
                {
                    Debug.Log($"[VERIFY] 载入真实载荷 {name}.json");
                    return resp;
                }
                Debug.LogWarning($"[VERIFY] 载荷 {name}.json 解析失败，改用构造值");
            }
            else
            {
                Debug.LogWarning($"[VERIFY] 找不到载荷 {path}，改用构造值（映射仍可验，但不代表真实后端 JSON）");
            }
            return new ChatResponse { reply = "呔！", emotion = fallbackEmotion, action = fallbackAction };
        }

        static void Check(string what, bool ok)
        {
            checks++;
            if (ok) Debug.Log($"[VERIFY] PASS  {what}");
            else { fails++; Debug.LogError($"[VERIFY] FAIL  {what}"); }
        }

        static void ExpectColor(string what, Renderer r, Color expect)
        {
            Color actual = r.material.color;
            bool ok = Mathf.Abs(actual.r - expect.r) < 0.02f
                   && Mathf.Abs(actual.g - expect.g) < 0.02f
                   && Mathf.Abs(actual.b - expect.b) < 0.02f;
            Check($"{what}（期望 {expect.r:0.00},{expect.g:0.00},{expect.b:0.00}；实际 {actual.r:0.00},{actual.g:0.00},{actual.b:0.00}）", ok);
        }

        static float ShakeTime(NpcController npc)
        {
            var f = typeof(NpcController).GetField("shakeTime", BindingFlags.NonPublic | BindingFlags.Instance);
            return f != null ? (float)f.GetValue(npc) : 0f;
        }

        static bool IsHostile(NpcController npc)
        {
            var f = typeof(NpcController).GetField("hostile", BindingFlags.NonPublic | BindingFlags.Instance);
            return f != null && (bool)f.GetValue(npc);
        }
    }
}
#endif
