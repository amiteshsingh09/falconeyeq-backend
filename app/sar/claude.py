"""
Generate SAR narrative using Claude AI.
"""
import anthropic

from app.config import settings


async def generate_sar_narrative(
    transaction: dict,
    customer: dict,
    rule_hits: list[dict],
    shap_output: dict | None,
    risk_score: float,
    risk_level: str,
) -> str:
    if not settings.ANTHROPIC_API_KEY:
        return _fallback_narrative(transaction, customer, rule_hits, risk_score, risk_level)

    client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

    top_reasons = []
    if shap_output and shap_output.get("top_reasons"):
        for r in shap_output["top_reasons"][:3]:
            top_reasons.append(f"- {r['feature']}: impact {r['impact']:+.3f}")

    rules_text = "\n".join(
        f"- {h['rule_name']} (severity: {h['severity']}): {h.get('description', '')}"
        for h in rule_hits
    ) or "None"

    prompt = f"""You are a compliance officer at a UAE bank. Write a professional Suspicious Transaction Report (STR) narrative for submission to UAE FIU via goAML.

Transaction Details:
- Reference: {transaction.get('reference', 'N/A')}
- Amount: {transaction.get('settlement_amount', 0)} {transaction.get('settlement_currency', 'AED')}
- Date: {transaction.get('date_created', 'N/A')}
- Sender: {transaction.get('sender_first_name', '')} {transaction.get('sender_last_name', '')} ({transaction.get('sender_country', 'N/A')})
- Receiver: {transaction.get('receiver_first_name', '')} {transaction.get('receiver_last_name', '')} ({transaction.get('receiver_country', 'N/A')})
- Merchant: {transaction.get('merchant_name', 'N/A')}
- Risk Score: {risk_score}/100 ({risk_level})

AML Rules Triggered:
{rules_text}

Top ML Risk Factors:
{chr(10).join(top_reasons) or 'N/A'}

Customer Profile:
- Risk Level: {customer.get('risk_level', 'N/A')}
- PEP: {'Yes' if customer.get('is_pep') else 'No'}
- Sanctioned: {'Yes' if customer.get('is_sanctioned') else 'No'}
- FATF Country: {'Yes' if customer.get('is_fatf') else 'No'}

Write a 3-4 paragraph STR narrative that:
1. Describes the suspicious activity clearly and factually
2. Explains why it is suspicious based on the AML rules and ML flags
3. Describes the customer risk profile
4. States the recommended action

Be professional, factual, and concise. Do not include speculation."""

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=800,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


def _fallback_narrative(
    transaction: dict,
    customer: dict,
    rule_hits: list[dict],
    risk_score: float,
    risk_level: str,
) -> str:
    rules = ", ".join(h["rule_name"] for h in rule_hits) or "None"
    return (
        f"This Suspicious Transaction Report concerns transaction reference "
        f"{transaction.get('reference', 'N/A')} for "
        f"{transaction.get('settlement_amount', 0)} {transaction.get('settlement_currency', 'AED')} "
        f"dated {transaction.get('date_created', 'N/A')}. "
        f"The transaction was flagged with a risk score of {risk_score}/100 ({risk_level}). "
        f"AML rules triggered: {rules}. "
        f"Customer risk level: {customer.get('risk_level', 'N/A')}. "
        f"This report is submitted for further review by the Financial Intelligence Unit."
    )
