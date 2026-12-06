import json
import hmac
import hashlib
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean

def _validate_cnpj(cnpj: str) -> bool:
    """Validates Brazilian CNPJ using Mod-11 algorithm."""
    c = re.sub(r'\D', '', cnpj)
    if len(c) != 14: return False
    def calc(digits, weights):
        s = sum(int(d) * w for d, w in zip(digits, weights))
        res = s % 11
        return 0 if res < 2 else 11 - res
    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    w2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return c[-2:] == f"{calc(c[:12], w1)}{calc(c[:13], w2)}"

def _calculate_risk_score(engagement: int, delay: int, days_to_renewal: int) -> float:
    """Computes churn risk (0-100) using weighted decay factors."""
    # Logic: High engagement (100) reduces risk, high delay (30+) increases risk, low days increases urgency
    e_score = max(0, min(100, engagement))
    d_score = max(0, 100 - (delay * 3.33))
    u_score = max(0, 100 - (days_to_renewal / 90 * 100))
    
    # Weighted calculation: Engagement (40%), Payment Delay (40%), Urgency (20%)
    score = (e_score * 0.4) + (d_score * 0.4) + (u_score * 0.2)
    return float(Decimal(score).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """Executes RevOps domain logic for HubSpot App."""
    if not isinstance(payload, dict):
        raise ValueError("Invalid payload format")

    now = datetime.now(timezone.utc)

    if action == "calculate_churn_risk_score":
        score = _calculate_risk_score(
            payload.get("last_engagement_score", 50),
            payload.get("historical_payment_delay_days", 0),
            payload.get("days_until_renewal", 90)
        )
        return {
            "deal_id": payload.get("deal_id"),
            "risk_score": score,
            "risk_level": "CRITICAL" if score > 75 else "MEDIUM" if score > 40 else "LOW",
            "timestamp": now.isoformat()
        }

    elif action == "trigger_renewal_escalation":
        return {
            "status": "ESCALATED",
            "sla_deadline": (now + timedelta(days=2)).isoformat(),
            "priority": "P1" if payload.get("risk_score", 0) > 70 else "P2",
            "action_required": "CSM_OUTREACH"
        }

    elif action == "forecast_expansion_mrr":
        mrr = Decimal(str(payload.get("current_mrr", 0)))
        growth = Decimal("1.15") if payload.get("is_upsell_eligible") else Decimal("1.02")
        return {
            "current_mrr": float(mrr),
            "forecasted_mrr": float((mrr * growth).quantize(Decimal('0.01'))),
            "confidence_interval": "85%"
        }

    return {"error": "Unknown action", "action": action}

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """Classifies and processes HubSpot CRM/Billing webhooks."""
    handled = False
    result = {}
    
    if event_type in ["invoice.payment_failed", "PAYMENT_OVERDUE"]:
        result = execute_action("calculate_churn_risk_score", {
            "deal_id": payload.get("object_id"),
            "last_engagement_score": 20,
            "historical_payment_delay_days": 30
        }, tenant_ctx)
        handled = True
        
    elif event_type == "deal.property_change":
        handled = True
        result = {"status": "sync_required", "event": "mrr_update"}

    return {
        "handled": handled,
        "event_type": event_type,
        "output": result,
        "processed_at": datetime.now(timezone.utc).isoformat()
    }

def verify_hubspot_signature(signature: str, secret: str, body: str) -> bool:
    """Verifies HMAC-SHA256 signature for incoming webhooks."""
    expected = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)