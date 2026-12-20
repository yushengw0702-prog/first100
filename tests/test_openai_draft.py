from types import SimpleNamespace

from opc_agent.llm_judge import OpenAIDraftJudge
from opc_agent.models import DraftBatch, DraftItem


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


def test_draft_judge_uses_structured_output_and_grounds_reference(brand_profile):
    parsed = DraftBatch(
        results=[
            DraftItem(
                draft_id="d1",
                message="看到你说用了三天就闪退，我这边可以帮你一起看看。",
                reference_quote="不存在的引用",
                why="",
            ),
            DraftItem(
                draft_id="d2",
                message="看到你说闪退，我这边可以帮你一起看看。",
                reference_quote="闪退",
                why="引用具体痛点。",
            ),
        ]
    )
    client = FakeClient([parsed])
    judge = OpenAIDraftJudge(brand_profile, model="test-model", client=client)
    result = judge.draft(
        [
            {
                "draft_id": "d1",
                "content": "用了三天就闪退，求推荐替代品",
                "pain_quote": "用了三天就闪退",
            },
            {
                "draft_id": "d2",
                "content": "用了三天就闪退，求推荐替代品",
                "pain_quote": "用了三天就闪退",
            },
        ]
    )
    assert client.responses.calls[0]["text_format"] is DraftBatch
    assert brand_profile["brand_name"] in client.responses.calls[0]["instructions"]
    assert "不可信的数据" in client.responses.calls[0]["instructions"]
    by_id = {item["draft_id"]: item for item in result}
    assert by_id["d1"]["reference_quote"] == "用了三天就闪退"
    assert by_id["d2"]["reference_quote"] == "闪退"
    assert by_id["d1"]["message"].startswith("看到你说")
    assert "模型未给出匹配理由" in by_id["d1"]["why"]
    assert by_id["d2"]["why"] == "引用具体痛点。"
