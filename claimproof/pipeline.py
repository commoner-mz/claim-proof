"""审计管线：抽取 → 规则 → 证据 → 追问 → 终审。

CLI 和评测共用这里，避免「跑出来一套、评测算出另一套」。
"""

from __future__ import annotations

from . import rules
from .evidence import verify
from .extract import extract, parse_frontmatter
from .probe import run_probes
from .providers import make_provider
from .schema import AuditReport, ClaimReport
from .verdict import judge


def audit_claims(
    text: str,
    meta: dict[str, str],
    facts: dict,
    provider,
    as_of: str | None = None,
    layers: int = 3,
) -> list[ClaimReport]:
    reports: list[ClaimReport] = []
    for claim in extract(text, meta):
        hits = [hit for rule in rules.ALL_RULES for hit in rule(claim)]
        evidence = verify(claim, facts, meta, as_of)
        probes = run_probes(claim, provider, layers=layers)
        reports.append(judge(claim, evidence, hits, probes))
    return reports


def audit(
    text: str,
    facts: dict,
    as_of: str | None = None,
    provider_name: str = "stub",
    layers: int = 3,
    source: str = "",
) -> AuditReport:
    meta, body = parse_frontmatter(text)
    provider = make_provider(provider_name)
    return AuditReport(
        entity=meta.get("entity", "Unknown"),
        source=source,
        as_of=as_of or meta.get("as_of", "") or "",
        demo=bool(facts.get("synthetic_demo")),
        claims=audit_claims(body, meta, facts, provider, as_of, layers),
    )
