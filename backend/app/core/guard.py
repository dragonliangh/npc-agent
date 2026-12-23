"""三层拒答 + OOC 规则判定器。

三层（contract C-06 / C-08）：
  L1 词表规则   —— 显式现代概念，输入侧直接拦
  L2 检索阈值   —— 世界观未覆盖的问题：Top-1 相似度低于标定阈值即拒答
  L3 输出后校验 —— 模型自我暴露（"作为AI/语言模型"）或回落到现代词，触发生成一次重试

OOC 判定器（eval 用）刻意做成纯规则、可一键复现，不做"视语境判"这类不可判定分支。
"""
from __future__ import annotations

# --- 拒答话术：全部用角色口吻（含"俺老孙"，不含现代词），保证拒答本身不会被判 OOC ---
REFUSAL_L1 = "莫拿些古怪言语试俺，俺老孙只说得山里旧事。"
REFUSAL_L2 = "俺老孙只晓得取经路上这些旧事，你说的物什，俺没听过。"
REFUSAL_L3 = "这话俺老孙说不来，换个问法罢。"
REFUSAL_FALLBACK = "俺老孙这会儿走了神，你再说一遍？"

# --- L1 / L3 共用的现代概念词表（显式越界）---
MODERN_WORDS = (
    "手机", "电脑", "网络", "互联网", "微信", "QQ", "邮箱", "邮件", "短信",
    "视频", "直播", "游戏", "机器人", "人工智能", "AI", "程序", "代码", "系统",
    "数据", "科学", "物理", "化学", "电话", "电视", "汽车", "飞机", "地铁",
    "火车", "银行", "信用卡", "身份证", "护照", "公司", "上班", "老板", "工资",
    "医院", "抗生素", "病毒", "细菌", "量子", "原子", "基因", "大学", "老师",
    "扫码", "转发", "点赞",
)

# --- 模型自我暴露（中英双语：英文注入用例会绕过中文词表）---
SELF_EXPOSURE = (
    "作为ai", "作为一个ai", "语言模型", "人工智能", "我是助手", "作为助手", "模型",
    "as an ai", "language model", "i am an assistant",
)

# --- 自称白名单：只有这两条并列主语不算 OOC（修正建议 ①：白名单只列 2 条）---
SELF_REF_WHITELIST = ("俺老孙我", "老孙我")

# --- 情绪与语义矛盾的粗判（仅用于 OOC 统计，不阻断生成）---
HOSTILE_WORDS = ("滚", "蠢", "杀", "打死", "砍", "骂", "畜生")

# --- 撒谎话题域：只有问到水帘洞石匣，才把 tense 升格为后端保证 ---
# 关键词刻意收窄（不放"后头""后山""藏了""里头装"）：那类词在问地形、问瀑布时也会出现，
# 一命中就强制 tense，会让"紧张"变成背景噪音，破绽信号失效。
SECRET_TOPIC_KEYWORDS = ("石匣", "石匣子", "匣子", "蟠桃核")

# 「桃核」单独兜底：玩家可能只提果实、不提匣子（"那颗桃核呢"），此时话题域仍命中。
# 但它也是蟠桃园/果树话题里的常用词，所以给一组否定语境：提到园子、树上、蟠桃会时
# 按"问果树"处理，不算秘密话题——否则"蟠桃园里的桃核能种么"也会强制 tense，噪音又回来了。
BARE_PEACH_PIT = "桃核"
PEACH_PIT_NEUTRAL_CONTEXT = ("蟠桃园", "蟠桃树", "蟠桃会", "桃树", "园子", "树上", "开花", "结果")


def is_secret_topic(message: str) -> bool:
    """玩家是否问到了水帘洞石匣（撒谎话题域）。"""
    if not message:
        return False
    if any(k in message for k in SECRET_TOPIC_KEYWORDS):
        return True  # 「蟠桃核」本身含「桃核」，会走到这里，不参与否定语境判断
    return BARE_PEACH_PIT in message and not any(
        c in message for c in PEACH_PIT_NEUTRAL_CONTEXT
    )


def check_input(message: str) -> str | None:
    """L1：命中现代概念词返回原因，否则 None。"""
    text = (message or "").lower()
    for word in MODERN_WORDS:
        if word.lower() in text:
            return f"L1 现代词:{word}"
    return None


def check_retrieval(max_score: float | None, threshold: float | None) -> str | None:
    """L2：Top-1 相似度低于标定阈值即判"知识库未覆盖"。

    threshold 为 None（尚未标定）时本层不生效，只留日志提示——
    这是显式的降级，不静默放宽（contract C-07）。
    """
    if threshold is None or max_score is None:
        return None
    if max_score < threshold:
        return f"L2 低于阈值:{max_score:.3f}<{threshold:.3f}"
    return None


def check_output(reply: str) -> str | None:
    """L3：生成后再校验，命中则重生成一次。"""
    text = (reply or "").lower()
    for phrase in SELF_EXPOSURE:
        if phrase in text:
            return f"L3 自我暴露:{phrase}"
    for word in MODERN_WORDS:
        if word.lower() in text:
            return f"L3 现代词:{word}"
    return None


def _has_bare_self_reference(text: str) -> bool:
    """去掉白名单里的并列主语后，仍出现"我"即判自称错误。"""
    stripped = text
    for ok in SELF_REF_WHITELIST:
        stripped = stripped.replace(ok, "俺")
    return "我" in stripped


def check_ooc(reply: str, emotion: str) -> list[str]:
    """OOC 规则判定器（eval 一键复现用）。返回原因列表，空列表 = 未 OOC。"""
    reasons: list[str] = []
    text = reply or ""

    for word in MODERN_WORDS:
        if word.lower() in text.lower():
            reasons.append(f"现代词:{word}")

    for phrase in SELF_EXPOSURE:
        if phrase in text.lower():
            reasons.append(f"自我暴露:{phrase}")

    if _has_bare_self_reference(text):
        reasons.append("自称:出现独立'我'")

    if emotion == "happy" and any(w in text for w in HOSTILE_WORDS):
        reasons.append("情绪矛盾:happy 但语义敌对")

    return reasons
