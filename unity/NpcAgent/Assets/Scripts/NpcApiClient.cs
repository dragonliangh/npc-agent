// HTTP 客户端：非流式一次性 JSON（MVP 决策，见 docs/design.md D-03）。
// 失败降级：网络/解析/空响应都走 onError，UI 显示"俺老孙走了神"，不把裸 JSON 抛给界面。
using System;
using System.Collections;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

namespace NpcAgent
{
    public class NpcApiClient : MonoBehaviour
    {
        public static NpcApiClient Instance;

        [Header("后端地址")]
        public string baseUrl = "http://127.0.0.1:8000";
        [Header("会话（单玩家 demo 用常量；多客户端才需要区分）")]
        public string sessionId = "demo";
        public string npcId = "sunwukong";

        void Awake()
        {
            Instance = this;
        }

        public void Send(string message, Action<ChatResponse> onOk, Action<string> onError)
        {
            StartCoroutine(Post(message, onOk, onError));
        }

        IEnumerator Post(string message, Action<ChatResponse> onOk, Action<string> onError)
        {
            var req = new ChatRequest { session_id = sessionId, npc_id = npcId, message = message };
            string body = JsonUtility.ToJson(req);

            // 假设输入格式：UTF-8 JSON；后端校验 message 非空且 <=500 字
            using (var www = new UnityWebRequest(baseUrl + "/chat", "POST"))
            {
                www.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(body));
                www.downloadHandler = new DownloadHandlerBuffer();
                www.SetRequestHeader("Content-Type", "application/json");
                // 性能隐患/兜底：后端 P50 目标 3s，这里给 30s 硬超时，超时按失败处理
                www.timeout = 30;

                yield return www.SendWebRequest();

                if (www.result != UnityWebRequest.Result.Success)
                {
                    onError?.Invoke($"连接失败({www.responseCode}): {www.error}");
                    yield break;
                }

                ChatResponse resp = null;
                try
                {
                    resp = JsonUtility.FromJson<ChatResponse>(www.downloadHandler.text);
                }
                catch (Exception e)
                {
                    onError?.Invoke("响应解析失败: " + e.Message);
                    yield break;
                }

                if (resp == null || string.IsNullOrEmpty(resp.reply))
                {
                    onError?.Invoke("响应为空");
                    yield break;
                }

                onOk?.Invoke(resp);
            }
        }
    }
}
