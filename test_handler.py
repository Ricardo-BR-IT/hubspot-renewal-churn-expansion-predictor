import pytest
from handler import execute_action, handle_webhook

def test_calculate_churn_risk_score_standard():
    """Test primary action with standard payload and verify invariants."""
    payload = {
        "deal_id": "987654321",
        "days_until_renewal": 45,
        "last_engagement_score": 72,
        "historical_payment_delay_days": 12
    }
    result = execute_action("calculate_churn_risk_score", payload, {})
    
    # Calculation:
    # e_score = 72 * 0.4 = 28.8
    # d_score = (100 - (12 * 3.33)) * 0.4 = (100 - 39.96) * 0.4 = 60.04 * 0.4 = 24.016
    # u_score = (100 - (45 / 90 * 100)) * 0.2 = (100 - 50) * 0.2 = 10.0
    # Total = 28.8 + 24.016 + 10.0 = 62.816 -> 62.82
    assert result["deal_id"] == "987654321"
    assert result["risk_score"] == 62.82
    assert result["risk_level"] == "MEDIUM"
    assert "timestamp" in result

def test_secondary_actions_edge_cases():
    """Test escalation and expansion logic with B2B edge cases."""
    # Escalation P1 check
    esc_res = execute_action("trigger_renewal_escalation", {"risk_score": 85}, {})
    assert esc_res["priority"] == "P1"
    assert esc_res["status"] == "ESCALATED"
    
    # Expansion MRR check
    exp_res = execute_action("forecast_expansion_mrr", {"current_mrr": 1000, "is_upsell_eligible": True}, {})
    assert exp_res["forecasted_mrr"] == 1150.0
    
    # Expansion MRR check (no upsell)
    exp_res_low = execute_action("forecast_expansion_mrr", {"current_mrr": 1000, "is_upsell_eligible": False}, {})
    assert exp_res_low["forecasted_mrr"] == 1020.0

def test_handle_webhook_integration():
    """Verify webhook classification logic."""
    payload = {"object_id": "12345"}
    result = handle_webhook("invoice.payment_failed", payload, {})
    
    assert result["handled"] is True
    assert result["event_type"] == "invoice.payment_failed"
    assert result["output"]["deal_id"] == "12345"
    assert "processed_at" in result

def test_boundary_and_invalid_values():
    """Test resilience against extreme inputs and unknown actions."""
    # Zero values
    zero_res = execute_action("calculate_churn_risk_score", {
        "last_engagement_score": 0,
        "historical_payment_delay_days": 0,
        "days_until_renewal": 0
    }, {})
    assert zero_res["risk_score"] == 60.0 # (0*0.4) + (100*0.4) + (100*0.2)
    
    # Extreme values (clamping)
    extreme_res = execute_action("calculate_churn_risk_score", {
        "last_engagement_score": 999,
        "historical_payment_delay_days": 999,
        "days_until_renewal": 999
    }, {})
    assert extreme_res["risk_score"] == 40.0 # (100*0.4) + (0*0.4) + (0*0.2)
    
    # Unknown action
    unknown = execute_action("invalid_action", {}, {})
    assert "error" in unknown
    assert unknown["action"] == "invalid_action"
    
    # Invalid payload type
    with pytest.raises(ValueError, match="Invalid payload format"):
        execute_action("calculate_churn_risk_score", "not_a_dict", {})

def test_webhook_sync_event():
    """Verify deal property change event handling."""
    result = handle_webhook("deal.property_change", {}, {})
    assert result["handled"] is True
    assert result["output"]["status"] == "sync_required"