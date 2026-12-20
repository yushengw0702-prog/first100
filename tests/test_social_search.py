from types import SimpleNamespace

from opc_agent.social_search import WebSearchBatch, WebSearchItem, search_from_web


class FakeResponse:
    def __init__(self, results, with_search_call=True):
        self.output_parsed = WebSearchBatch(results=results)
        self.output = [SimpleNamespace(type="web_search_call")] if with_search_call else []


class FakeResponses:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class FakeClient:
    def __init__(self, response):
        self.responses = FakeResponses(response)


def test_web_search_provider_requires_search_call_and_platform_domains():
    results = [
        WebSearchItem(
            title="抖音作品",
            author_name="作者",
            url="https://www.douyin.com/video/123",
            summary="摘要",
        ),
        WebSearchItem(
            title="错误域名",
            author_name="作者",
            url="https://example.com/video/123",
            summary="摘要",
        ),
        WebSearchItem(
            title="",
            author_name="",
            url="https://www.douyin.com/hashtag/1",
            summary="",
        ),
        WebSearchItem(
            title="搜索结果页",
            author_name="",
            url="https://www.douyin.com/search/%E5%92%96%E5%95%A1",
            summary="摘要",
        ),
    ]
    client = FakeClient(FakeResponse(results=results))
    found, errors, providers = search_from_web(
        ["通勤咖啡"],
        ["douyin"],
        2,
        api_key=None,
        model="test-model",
        client=client,
    )
    assert len(found) == 1
    assert found[0]["url"] == "https://www.douyin.com/video/123"
    assert found[0]["source"] == "openai_web_search"
    assert any("已过滤" in error for error in errors)
    assert providers == ["openai_web_search"]
    assert client.responses.calls[0]["tools"] == [{"type": "web_search_preview"}]
    assert client.responses.calls[0]["text_format"] is WebSearchBatch

    no_search = FakeClient(FakeResponse(results=results, with_search_call=False))
    found, errors, providers = search_from_web(
        ["通勤咖啡"],
        ["douyin"],
        2,
        api_key=None,
        model="test-model",
        client=no_search,
    )
    assert found == []
    assert any("没有执行联网搜索" in error for error in errors)
    assert providers == []


def test_web_search_falls_back_to_plain_json_when_structured_parse_fails():
    class FailingParseResponses:
        def __init__(self):
            self.calls = []

        def parse(self, **kwargs):
            self.calls.append(kwargs)
            raise RuntimeError("structured parse failed")

        def create(self, **kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(
                output_text=(
                    '{"results": [{"title": "通勤咖啡作品", "author_name": "作者", '
                    '"url": "https://www.douyin.com/video/123", "summary": "摘要", '
                    '"likes": "10", "comments": "2"}]}'
                ),
                output=[SimpleNamespace(type="web_search_call")],
            )

    class Client:
        def __init__(self):
            self.responses = FailingParseResponses()

    client = Client()
    found, errors, providers = search_from_web(
        ["通勤咖啡"],
        ["douyin"],
        3,
        api_key=None,
        model="test-model",
        client=client,
    )
    assert len(found) == 1
    assert found[0]["url"] == "https://www.douyin.com/video/123"
    assert providers == ["openai_web_search"]
    assert len(client.responses.calls) == 3  # two structured attempts + plain-JSON fallback
    assert client.responses.calls[-1]["tools"] == [{"type": "web_search_preview"}]
