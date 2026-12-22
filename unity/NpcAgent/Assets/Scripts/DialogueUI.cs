// 对话面板：输入框 + 打字机 + 好感度显示。
// 打字机是"表现层"效果，不是真流式（docs/design.md D-03 的取舍说明）。
using System.Collections;
using UnityEngine;
using UnityEngine.UI;

namespace NpcAgent
{
    public class DialogueUI : MonoBehaviour
    {
        public GameObject panel;
        public InputField inputField;
        public Text replyText;
        public Text affectionText;
        public Button sendButton;

        public float charInterval = 0.03f;

        NpcController target;
        Coroutine typing;

        public bool IsOpen => panel != null && panel.activeSelf;

        void Awake()
        {
            if (sendButton != null) sendButton.onClick.AddListener(OnSend);
            if (panel != null) panel.SetActive(false);
        }

        public void Open(NpcController npc)
        {
            target = npc;
            panel.SetActive(true);
            replyText.text = "";
            inputField.text = "";
            inputField.ActivateInputField();
            if (affectionText != null) affectionText.text = "好感：--";
        }

        public void Close()
        {
            panel.SetActive(false);
            if (typing != null) StopCoroutine(typing);
        }

        void Update()
        {
            if (IsOpen && Input.GetKeyDown(KeyCode.Escape)) Close();
        }

        void OnSend()
        {
            string message = (inputField.text ?? "").Trim();
            if (message.Length == 0) return;

            inputField.text = "";
            replyText.text = "……";
            SetBusy(true);

            NpcApiClient.Instance.Send(
                message,
                resp => OnReply(resp),
                err =>
                {
                    SetBusy(false);
                    replyText.text = "俺老孙这会儿走了神，你再说一遍？";
                    Debug.LogWarning("[UI] " + err);
                });
        }

        void OnReply(ChatResponse resp)
        {
            SetBusy(false);

            if (target != null) target.ApplyReply(resp);

            if (affectionText != null)
            {
                string sign = resp.affection_delta > 0 ? "+" : "";
                affectionText.text = $"好感：{resp.affection_total}（{sign}{resp.affection_delta}）";
            }

            if (typing != null) StopCoroutine(typing);
            typing = StartCoroutine(TypeText(resp.reply));
        }

        void SetBusy(bool busy)
        {
            if (sendButton != null) sendButton.interactable = !busy;
            if (inputField != null) inputField.interactable = !busy;
        }

        IEnumerator TypeText(string full)
        {
            replyText.text = "";
            foreach (char c in full)
            {
                replyText.text += c;
                yield return new WaitForSeconds(charInterval);
            }
        }
    }
}
