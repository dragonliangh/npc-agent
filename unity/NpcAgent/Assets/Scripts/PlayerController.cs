// 玩家：WASD 走动，靠近 NPC 按 E 开对话。
// 核心玩法约束：对话面板打开时锁移动，避免"边跑边聊"破坏状态机语义。
using UnityEngine;

namespace NpcAgent
{
    [RequireComponent(typeof(CharacterController))]
    public class PlayerController : MonoBehaviour
    {
        public float moveSpeed = 4f;
        public float gravity = -20f;
        public float talkRadius = 3f;

        public NpcController npc;
        public DialogueUI dialogueUI;

        CharacterController controller;
        float verticalSpeed;

        void Awake()
        {
            controller = GetComponent<CharacterController>();
        }

        void Update()
        {
            if (dialogueUI != null && dialogueUI.IsOpen) return;

            float h = Input.GetAxisRaw("Horizontal");
            float v = Input.GetAxisRaw("Vertical");
            Vector3 dir = new Vector3(h, 0f, v).normalized;

            if (controller.isGrounded) verticalSpeed = -1f;
            else verticalSpeed += gravity * Time.deltaTime;

            controller.Move((dir * moveSpeed + Vector3.up * verticalSpeed) * Time.deltaTime);

            if (dir.sqrMagnitude > 0.01f)
                transform.rotation = Quaternion.LookRotation(dir);

            // 核心逻辑行：靠近 + 按 E = 进入对话
            if (npc != null && dialogueUI != null &&
                Vector3.Distance(transform.position, npc.transform.position) <= talkRadius &&
                Input.GetKeyDown(KeyCode.E))
            {
                dialogueUI.Open(npc);
            }
        }
    }
}
