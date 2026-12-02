from dashboard.pages import conversations


def _call(service: str, contents: list[str], answer: str) -> dict[str, object]:
    return {
        "service": service,
        "messages": [{"role": "human", "content": c} for c in contents],
        "response": {"role": "ai", "content": answer},
    }


def test_agent_turns_are_grouped_into_one_conversation() -> None:
    first = _call("documents", ["system", "task"], "search")
    second = _call("documents", ["system", "task", "search", "tool result"], "verdict")
    other = _call("orchestrator", ["classify"], "RELEVANT")
    groups = conversations([other, first, second])
    assert [len(g) for g in groups] == [1, 2]


def test_unrelated_calls_with_same_service_stay_separate() -> None:
    a = _call("documents", ["doc A prompt"], "x")
    b = _call("documents", ["doc B prompt"], "y")
    assert [len(g) for g in conversations([a, b])] == [1, 1]
