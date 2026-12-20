from pathlib import Path

import pytest

from opc_agent.config import load_rules, load_weights

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def rules():
    return load_rules()


@pytest.fixture(scope="session")
def weights():
    return load_weights()


@pytest.fixture(scope="session")
def sample_csv():
    return ROOT / "data" / "sample_comments.csv"


@pytest.fixture(scope="session")
def brand_profile():
    return {
        "brand_name": "测试 OPC",
        "operator": "一人公司",
        "product": "用户需求梳理与轻量自动化工具",
        "target_customer": "在评论中描述具体痛点、正在寻找办法的个人和小团队",
        "offer": "可以先用 15 分钟把场景聊清楚，再判断有没有必要做一个小工具",
        "proof": "",
        "tone": "简短、平等、不推销",
        "cta": "如果方便，想请教一下你现在最卡的是哪一步？",
        "contact": "",
        "constraints": [],
    }
