// NPC：把后端结构化输出翻译成可见表现（docs/design.md D-02）。
// 状态权威在后端 —— 这里只读 affection_total 渲染，绝不本地改数值。
using System.Collections;
using UnityEngine;
using UnityEngine.UI;

namespace NpcAgent
{
    public class NpcController : MonoBehaviour
    {
        public PlayerController player;

        [Header("气泡（World Space Canvas 里的 Text）")]
        public Text bubbleText;
        public GameObject bubbleRoot;
        public float bubbleSeconds = 6f;

        [Header("追击")]
        public float chaseSpeed = 3.2f;
        public float stopDistance = 1.8f;

        Renderer bodyRenderer;
        bool hostile;
        string currentEmotion = "neutral";
        float shakeTime;

        void Awake()
        {
            bodyRenderer = GetComponent<Renderer>();
            if (bubbleRoot != null) bubbleRoot.SetActive(false);
            ApplyEmotion("neutral");
        }

        // 核心逻辑行：一次响应 = 一次表现更新 + 一次状态机切换
        public void ApplyReply(ChatResponse resp)
        {
            currentEmotion = string.IsNullOrEmpty(resp.emotion) ? "neutral" : resp.emotion;
            ApplyEmotion(currentEmotion);
            ShowBubble(resp.reply);

            hostile = resp.action == "attack";   // 事件驱动：attack 才追人
            if (resp.action == "give_item") ShowBubble(resp.reply + "\n（你得到：蟠桃核）");
        }

        public void ShowError(string message)
        {
            ShowBubble("俺老孙这会儿走了神，你再说一遍？");
            Debug.LogWarning("[NPC] " + message);
        }

        void Update()
        {
            if (hostile && player != null)
            {
                Vector3 to = player.transform.position - transform.position;
                to.y = 0f;
                if (to.magnitude > stopDistance)
                {
                    transform.position += to.normalized * chaseSpeed * Time.deltaTime;
                    transform.rotation = Quaternion.LookRotation(to.normalized);
                }
            }

            // 紧张/害怕：轻微抖动（表现层，不影响状态）
            if (shakeTime > 0f)
            {
                shakeTime -= Time.deltaTime;
                transform.localPosition += new Vector3(Mathf.Sin(Time.time * 40f) * 0.01f, 0f, 0f);
            }

            if (bubbleRoot != null && bubbleRoot.activeSelf && Camera.main != null)
            {
                // 气泡始终面向相机：直接用相机的旋转（billboard）。
                // 原先写 LookRotation(气泡-相机) 是背对相机，画布被背面剔除整块不可见；
                // 改 LookRotation(相机-气泡) 会因 forward 带 +Y 让 local X 翻向，文字变镜像。
                bubbleRoot.transform.rotation = Camera.main.transform.rotation;
            }
        }

        void ApplyEmotion(string emotion)
        {
            Color color;
            switch (emotion)
            {
                case "happy": color = new Color(0.45f, 0.95f, 0.5f); break;
                case "angry": color = new Color(0.95f, 0.25f, 0.2f); break;
                // tense = "可能在瞒你"，按 gameplay.md 用正黄 + 抖动 1.5s：
                // 偏橙的红黄会被读成"生气"，破绽信号就串味了。
                case "tense": color = new Color(1f, 0.92f, 0.016f); shakeTime = 1.5f; break;
                case "sad": color = new Color(0.45f, 0.55f, 0.95f); break;
                case "fearful": color = new Color(0.7f, 0.4f, 0.9f); shakeTime = 2f; break;
                default: color = Color.white; break;
            }
            if (bodyRenderer != null) bodyRenderer.material.color = color;
        }

        void ShowBubble(string text)
        {
            if (bubbleText == null) return;
            bubbleText.text = text;
            if (bubbleRoot != null)
            {
                bubbleRoot.SetActive(true);
                StopAllCoroutines();
                StartCoroutine(HideBubbleAfter(bubbleSeconds));
            }
        }

        IEnumerator HideBubbleAfter(float seconds)
        {
            yield return new WaitForSeconds(seconds);
            if (bubbleRoot != null) bubbleRoot.SetActive(false);
        }
    }
}
