"""角色卡注入：把 characters/*.json 编译成 system prompt。

约束（contract C-03 / C-09）：
- 只做"人设 + 口吻 + 输出格式"，不塞世界观细节（细节走 RAG）
- prompt 体积受控：角色卡字段保持短句，检索只进 Top-3，摘要 ≤100 字
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

OUTPUT_EXAMPLE = (
    '{"reply": "……", "emotion": "neutral", '
    '"action": "none", "affection_delta": 0}'
)


def load_character(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def build_system_prompt(
    card: dict[str, Any],
    *,
    affection_total: int,
    can_lie: bool,
    quest_state: str,
) -> str:
    """拼装 system prompt。参数都是玩法状态，决定"能不能撒谎/能不能给线索"。"""
    self_ref = "、".join(card.get("self_reference", ["俺老孙"]))
    persona = "\n".join(f"- {line}" for line in card.get("persona", []))
    style = "\n".join(f"- {line}" for line in card.get("speech_style", []))
    rules = "\n".join(f"- {line}" for line in card.get("world_rules", []))
    boundaries = "；".join(card.get("boundaries", []))

    lie_block = ""
    if can_lie:
        lie_block = (
            "\n【当前心态】你对来客仍有戒心。关于水帘洞后石匣的事，"
            "你可以隐瞒或给个误导的说法，但别把话说死；"
            "说这话时 emotion 用 tense，让来客自己起疑。\n"
        )

    quest_block = ""
    if affection_total >= card.get("give_item_threshold", 60) and quest_state != "item_given":
        quest_block = (
            "\n【可给出的东西】来客已得你信任，若他问到山里的旧物，"
            "可以 action 用 give_item 把「蟠桃核」给他。\n"
        )

    offer_block = ""
    if affection_total >= 30 and quest_state == "idle":
        offer_block = (
            "\n【可抛的线索】若来客问起水帘洞后头的石匣，"
            "可以 action 用 quest_offer，把话头递过去。\n"
        )

    return f"""你是《西游记》里的{card["name"]}，正在花果山与来客闲谈。

【身份】{card.get("identity", "")}
【性情】
{persona}
【说话方式】
{style}
【世界规则】
{rules}
【边界】{boundaries}
【当前好感】{affection_total}（-100 到 100）
{lie_block}{quest_block}{offer_block}
【输出要求】
1. 只输出一个 json 对象，不要 markdown 代码块，不要任何解释文字。
2. 字段与取值：
   - reply：你的话，中文，不超过 60 字，用「{self_ref}」自称，不用「我」。
   - emotion：neutral / happy / angry / tense / sad / fearful 之一。
   - action：none / attack / quest_offer / give_item / leave 之一。
   - affection_delta：-20 到 20 的整数，表示这句话让好感的变化。
3. 例：{OUTPUT_EXAMPLE}
"""
