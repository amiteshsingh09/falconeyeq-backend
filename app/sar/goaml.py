"""
goAML XML report generation for UAE FIU submission.
"""
from datetime import datetime
from xml.etree.ElementTree import Element, SubElement, tostring
from xml.dom import minidom


def generate_goaml_xml(
    submission: dict,
    sar: dict,
    transaction: dict,
    customer: dict,
    org: dict,
) -> str:
    root = Element("goAMLReport")
    root.set("xmlns", "http://www.unodc.org/goaml/en/")
    root.set("version", "1.0")

    # Report header
    report = SubElement(root, "report")
    _text(report, "submission_code", "E")
    _text(report, "report_code", "STR")
    _text(report, "entity_reference", submission.get("id", "")[:16])
    _text(report, "fiu_ref_number", submission.get("fiu_reference", ""))
    _text(report, "submission_date", datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S"))
    _text(report, "currency_code_local", "AED")

    # Reporting entity
    reporting = SubElement(report, "reporting_institution")
    _text(reporting, "institution_name", org.get("name", ""))
    _text(reporting, "goaml_id", org.get("goaml_org_id", ""))

    # Activity
    activity = SubElement(report, "activity")
    _text(activity, "activity_type", "FINANCIAL")
    _text(activity, "date_begin", str(transaction.get("date_created", ""))[:10])
    _text(activity, "date_end", str(transaction.get("date_created", ""))[:10])

    # Transaction
    txn_el = SubElement(activity, "transaction")
    _text(txn_el, "transaction_number", str(transaction.get("reference", "")))
    _text(txn_el, "transaction_amount", str(transaction.get("settlement_amount", "")))
    _text(txn_el, "transaction_currency", str(transaction.get("settlement_currency", "AED")))
    _text(txn_el, "date_transaction", str(transaction.get("date_created", ""))[:10])

    # From party (sender)
    from_party = SubElement(txn_el, "from_party")
    from_funds = SubElement(from_party, "from_funds_code")
    from_funds.text = transaction.get("funding_source", "UNKNOWN")
    from_person = SubElement(from_party, "t_from_person")
    _text(from_person, "first_name", customer.get("first_name", ""))
    _text(from_person, "last_name", customer.get("last_name", ""))
    _text(from_person, "nationality1", customer.get("nationality", "AE"))
    _text(from_person, "residence", customer.get("country", "AE"))

    # To party (receiver)
    to_party = SubElement(txn_el, "to_party")
    to_person = SubElement(to_party, "t_to_person")
    _text(to_person, "first_name", transaction.get("receiver_first_name", ""))
    _text(to_person, "last_name", transaction.get("receiver_last_name", ""))
    _text(to_person, "residence", transaction.get("receiver_country", ""))

    # Narrative
    _text(report, "reason", sar.get("final_narrative") or sar.get("ai_narrative") or "")

    raw = tostring(root, encoding="unicode")
    return minidom.parseString(raw).toprettyxml(indent="  ")


def _text(parent: Element, tag: str, text: str) -> Element:
    el = SubElement(parent, tag)
    el.text = text
    return el
