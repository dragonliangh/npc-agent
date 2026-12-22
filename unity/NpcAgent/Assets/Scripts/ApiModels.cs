// 后端契约的 C# 镜像。
// 硬约束（docs/contract.md C-04/C-05）：字段扁平，拒绝嵌套字典 —— JsonUtility 不支持 Dictionary。
using System;

namespace NpcAgent
{
    [Serializable]
    public class ChatRequest
    {
        public string session_id;
        public string npc_id;
        public string message;
    }

    [Serializable]
    public class WorldStateDto
    {
        public string npc_id;
        public int affection_total;
        public string quest_state;
        public string[] inventory;
    }

    [Serializable]
    public class ChatResponse
    {
        public string reply;
        public string emotion;        // neutral/happy/angry/tense/sad/fearful
        public string action;         // none/attack/quest_offer/give_item/leave
        public int affection_delta;
        public int affection_total;
        public WorldStateDto state;
        public bool refused;
        public string refusal_layer;
        public float retrieval_max_score;
        public bool retrieval_cached;
        public bool retrieval_degraded;
        public bool json_failed;
        public int latency_ms;
    }
}
