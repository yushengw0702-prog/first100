import pytest

from opc_agent.config import DEFAULT_WEIGHTS_PATH, load_weights, weights_path_for_platform


def test_xiaohongshu_weights_are_platform_specific_and_distinct_from_douyin():
    douyin = load_weights()
    xhs = load_weights(platform="xiaohongshu")
    assert douyin["platform"] == "douyin"
    assert xhs["platform"] == "xiaohongshu"
    assert xhs["weights"] != douyin["weights"]
    assert sum(float(v) for v in xhs["weights"].values()) == pytest.approx(1.0)
    # 小红书：意愿 0.45 / 真人 0.25 / 新鲜度 0.30（与抖音 0.50 / 0.30 / 0.20 不同）
    assert xhs["weights"] == {"intent": 0.45, "real": 0.25, "freshness": 0.30}
    assert weights_path_for_platform("xiaohongshu").name == "weights_xiaohongshu.json"
    assert weights_path_for_platform("xhs") == weights_path_for_platform("xiaohongshu")
    assert weights_path_for_platform("douyin") == DEFAULT_WEIGHTS_PATH


def test_unknown_platform_weights_raise():
    with pytest.raises(FileNotFoundError):
        load_weights(platform="nosuchplatform")
