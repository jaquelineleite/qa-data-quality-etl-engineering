"""Generate evidence-based incident drafts with an optional AI classifier."""
import json
from pathlib import Path

CATEGORIES = {
    "missing": "Investigar filtros, junções e perdas na carga.",
    "extra": "Investigar duplicação e registros residuais no destino.",
    "count": "Investigar cardinalidade e duplicidades entre camadas.",
    "unknown": "Investigar a divergência com as evidências disponíveis.",
}


def build_incident(audit, *, classifier=None):
    status = audit["reconciliation_status"]
    if status == "PASSED":
        return None
    if status != "FAILED":
        raise ValueError("Invalid reconciliation status")
    counts = {}
    for key in ("source_records", "staging_records", "warehouse_records", "rejected_records"):
        value = audit[key]
        if type(value) is not int or value < 0:
            raise ValueError("Invalid record count")
        counts[key] = value
    for key in ("missing_in_warehouse", "extra_in_warehouse"):
        if not isinstance(audit[key], list):
            raise ValueError("Invalid reconciliation evidence")
        counts[key] = len(audit[key])
    candidates = []
    if counts["missing_in_warehouse"]:
        candidates.append("missing")
    if counts["extra_in_warehouse"]:
        candidates.append("extra")
    if counts["staging_records"] != counts["warehouse_records"]:
        candidates.append("count")
    candidates = candidates or ["unknown"]
    category = candidates[0]
    mode = "rules"
    if classifier is not None:
        try:
            proposed = classifier(dict(counts))
            if isinstance(proposed, str) and proposed in candidates:
                category = proposed
                mode = "ai_assisted"
        except Exception:
            mode = "rules_fallback"
        if mode == "rules":
            mode = "rules_fallback"
    return {
        "title": "Falha de reconciliação ETL",
        "severity": "High",
        "evidence": counts,
        "category": category,
        "recommendation": CATEGORIES[category],
        "impact": "Potencial inconsistência nos dados do warehouse.",
        "root_cause": "Não confirmada",
        "mode": mode,
        "review_required": True,
    }


def render_markdown(incident):
    lines = ["# " + incident["title"], "", "## Severidade proposta",
             incident["severity"], "", "## Evidências"]
    lines.extend(f"- {key}: {value}" for key, value in incident["evidence"].items())
    lines.extend(["", "## Impacto potencial", incident["impact"], "",
                  "## Investigação recomendada", incident["recommendation"], "",
                  "## Causa raiz", incident["root_cause"], "",
                  "Modo: " + incident["mode"], "",
                  "Rascunho sujeito à revisão humana."])
    return "\n".join(lines) + "\n"


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", default="reports/etl-audit.json")
    parser.add_argument("--output", default="reports/incident-draft.md")
    args = parser.parse_args()
    incident = build_incident(json.loads(Path(args.audit).read_text(encoding="utf-8")))
    if incident is None:
        print("No incident: reconciliation passed")
        return
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as file:
        file.write(render_markdown(incident))


if __name__ == "__main__":
    main()
