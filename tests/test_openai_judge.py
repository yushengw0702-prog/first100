from types import SimpleNamespace

from opc_agent.llm_judge import OpenAIJudge
from opc_agent.models import (
    IntentBatch,
    IntentItem,
    ProfileBatch,
    ProfileItem,
    RealSignalBatch,
    RealSignalItem,
)


class FakeResponse:
    def __init__(self, parsed):
        self.output_parsed = parsed
        self.usage = SimpleNamespace(input_tokens=1, output_tokens=1, total_tokens=2)


class FakeResponses:
    def __init__(self, parsed_items):
        self.queue = list(parsed_items)
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return FakeResponse(self.queue.pop(0))


class FakeClient:
    def __init__(self, parsed_items):
        self.responses = FakeResponses(parsed_items)


def _item(comment_id="c1"):
    return IntentItem(
        comment_id=comment_id,
        has_specific_pain=True,
        has_help_ask=True,
        agree_only=False,
        intent_score=90,
        pain_quote="闪退",
    )


def test_intent_retries_on_wrong_ids_and_uses_structured_output(rules):
    client = FakeClient(
        [
            IntentBatch(results=[_item("wrong-id")]),
            IntentBatch(results=[_item("c1")]),
        ]
    )
    judge = OpenAIJudge(rules, model="test-model", client=client)
    result = judge.intent([{"comment_id": "c1", "content": "用了三天就闪退，求推荐替代品"}])
    assert len(client.responses.calls) == 2
    assert client.responses.calls[0]["model"] == "test-model"
    assert client.responses.calls[0]["text_format"] is IntentBatch
    assert "不可信的数据" in client.responses.calls[0]["instructions"]
    assert result[0]["comment_id"] == "c1"
    assert result[0]["intent_score"] == 90
    assert result[0]["pain_quote"] == "闪退"


def test_real_signals_require_grounded_quotes(rules):
    parsed = RealSignalBatch(
        results=[
            RealSignalItem(
                comment_id="c1",
                promo=True,
                promo_quote="加微信",
                shill=False,
                shill_quote="",
                personal_detail=True,
                personal_detail_quote="随便编的",
                context_continuation=False,
                context_continuation_quote="",
                natural_speech=True,
                natural_quote="啊",
            )
        ]
    )
    judge = OpenAIJudge(rules, model="test-model", client=FakeClient([parsed]))
    result = judge.real_signals(
        [{"comment_id": "c1", "content": "加微信领资料，用了三天还是闪退，啊"}]
    )
    row = result[0]
    assert row["promo"] is True
    assert row["personal_detail"] is False
    assert row["natural_speech"] is True


def test_profiles_are_conservative_about_gender_and_age(rules):
    parsed = ProfileBatch(
        results=[
            ProfileItem(
                profile_id="p1",
                gender="女",
                gender_quote="宝妈",
                age_group="25-34岁",
                age_quote="宝妈",
                occupation="宝妈",
                occupation_quote="宝妈",
            ),
            ProfileItem(
                profile_id="p2",
                gender="女",
                gender_quote="我是女生",
                age_group="18-24岁",
                age_quote="今年20岁",
                occupation="学生",
                occupation_quote="我是学生",
            ),
        ]
    )
    judge = OpenAIJudge(rules, model="test-model", client=FakeClient([parsed]))
    result = judge.profiles(
        [
            {"profile_id": "p1", "content": "我是宝妈，孩子两岁"},
            {"profile_id": "p2", "content": "我是女生，今年20岁，我是学生"},
        ]
    )
    first, second = result
    assert first["gender"] == "未知"
    assert first["age_group"] == "未知"
    assert first["occupation"] == "宝妈"
    assert second["gender"] == "女"
    assert second["age_group"] == "18-24岁"
    assert second["occupation"] == "学生"
