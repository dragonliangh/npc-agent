from __future__ import annotations

from app.core.state import WorldStateStore


def test_default_state(conn):
    store = WorldStateStore(conn)
    state = store.get_or_create("s1", "sunwukong")
    assert state.affection_total == 0
    assert state.quest_state == "idle"
    assert state.inventory == []


def test_affection_clamped(conn):
    store = WorldStateStore(conn)
    store.apply("s1", "sunwukong", delta=50, action="none")
    state = store.apply("s1", "sunwukong", delta=50, action="none")
    assert state.affection_total == 100
    state = store.apply("s1", "sunwukong", delta=-999, action="none")
    assert state.affection_total == -100


def test_hostile_action_upgrade(conn):
    store = WorldStateStore(conn)
    state = store.apply("s1", "sunwukong", delta=-40, action="none")
    assert state.affection_total == -40
    assert store.effective_action(state, "none") == "attack"
    # 离开动作不被升级
    assert store.effective_action(state, "leave") == "leave"


def test_give_item_requires_affection(conn):
    store = WorldStateStore(conn)
    low = store.apply("s1", "sunwukong", delta=10, action="give_item")
    assert low.inventory == []

    high = store.apply("s2", "sunwukong", delta=70, action="give_item")
    assert "蟠桃核" in high.inventory
    assert high.quest_state == "item_given"

    again = store.apply("s2", "sunwukong", delta=0, action="give_item")
    assert again.inventory.count("蟠桃核") == 1


def test_quest_offer_transition(conn):
    store = WorldStateStore(conn)
    state = store.apply("s1", "sunwukong", delta=0, action="quest_offer")
    assert state.quest_state == "clue_offered"
    # 只推进一次，不覆盖后续状态
    store.apply("s1", "sunwukong", delta=70, action="give_item")
    state = store.apply("s1", "sunwukong", delta=0, action="quest_offer")
    assert state.quest_state == "item_given"


def test_set_affection(conn):
    store = WorldStateStore(conn)
    state = store.set_affection("s1", "sunwukong", -35)
    assert state.affection_total == -35
    state = store.set_affection("s1", "sunwukong", 999)
    assert state.affection_total == 100
