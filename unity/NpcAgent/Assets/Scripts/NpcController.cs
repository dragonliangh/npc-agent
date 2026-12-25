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

        [Header("抖动（tense / fearful）")]
        // 幅度单位是米。原来硬编码 0.01m，11m 视距下不到 1px，肉眼完全看不出（2026-12-25 人眼联调实测）。
        public float shakeAmplitude = 0.15f;
        public float shakeFrequency = 40f;

        Renderer bodyRenderer;
        bool hostile;
        string currentEmotion = "neutral";
        float shakeTime;
        Vector3 shakeOffset;      // 上一帧施加的抖动偏移，下一帧先撤回，避免累加漂移
        Color neutralColor = Color.white;   // 灰盒本色：neutral 时保持原色，不要刷成白

        void Awake()
        {
            bodyRenderer = GetComponent<Renderer>();
            // 先记住建模时上的灰盒材质色。不进 Play 时孙悟空是棕色，一进 Play 就变白，
            // 是因为 neutral 落到了 default 分支的 Color.white（2026-12-25 人眼联调发现）。
            if (bodyRenderer != null) neutralColor = bodyRenderer.material.color;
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
            // 先撤回上一帧的抖动偏移：追击要读 transform.position，
            // 而抖动如果写成 += 会累加，NPC 会一点点偏出去。
            transform.localPosition -= shakeOffset;
            shakeOffset = Vector3.zero;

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

            // 紧张/害怕：抖动（表现层，不影响状态）
            if (shakeTime > 0f)
            {
                shakeTime -= Time.deltaTime;
                float fade = Mathf.Clamp01(shakeTime / 0.4f);   // 末尾 0.4s 收幅度，别"啪"地停住
                float amp = shakeAmplitude * fade;
                shakeOffset = new Vector3(
                    Mathf.Sin(Time.time * shakeFrequency) * amp,
                    0f,
                    Mathf.Cos(Time.time * shakeFrequency * 0.7f) * amp * 0.35f);
                transform.localPosition += shakeOffset;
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
                default: color = neutralColor; break;   // neutral = 灰盒本色，不是白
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
