from opc_agent.scoring import composite_score, tier_for


def test_composite_and_tiers(weights):
    assert composite_score(90, 80, 100, weights) == 89.0
    assert tier_for(75, weights) == "A"
    assert tier_for(74.99, weights) == "B"
    assert tier_for(60, weights) == "B"
    assert tier_for(59.99, weights) == "C"
