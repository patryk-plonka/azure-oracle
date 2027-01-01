"""The crawl list (``refresh_sources``): POC seed data, validation, and operator actions.

Each operation runs in one transaction on a session the caller opens from
``create_session_factory()``. Only ``refresh_sources`` is written; ``sources`` is
read (never written) by :func:`seed_sources`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from models import Source
from refresh.models import SOURCE_TYPES, RefreshSource, SourceOrigin


class SourceListError(ValueError):
    """Invalid source-list input. Messages name the problem and the URL only."""


@dataclass(frozen=True)
class SourceSpec:
    url: str
    title: str
    source_type: str


@dataclass(frozen=True)
class SeedResult:
    added: int
    already_listed: int
    skipped: tuple[str, ...]


_LEARN = "https://learn.microsoft.com/en-us"
_ACR = "https://github.com/Azure/acr/issues"
_ACA = "https://github.com/microsoft/azure-container-apps/issues"

# The POC report's §6 source list. The report is no longer in the repository, so
# this is the authoritative copy. Item 10 ("Product GitHub repo issues") expands
# to the six issues it names; titles and types as in
# concept/azure_limitations_db.csv.
POC_SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec(
        f"{_LEARN}/azure/azure-resource-manager/management/azure-subscription-service-limits",
        "Azure subscription and service limits, quotas, and constraints",
        "learn_docs",
    ),
    SourceSpec(
        f"{_LEARN}/troubleshoot/azure/firewall/firewall-known-issues",
        "Azure Firewall known issues and limitations",
        "learn_troubleshoot",
    ),
    SourceSpec(
        f"{_LEARN}/azure/storage/blobs/secure-file-transfer-protocol-known-issues",
        "Limitations & known issues with SFTP in Azure Blob Storage",
        "learn_docs",
    ),
    SourceSpec(
        f"{_LEARN}/azure/azure-resource-manager/troubleshooting/common-deployment-errors",
        "Troubleshoot common Azure deployment errors",
        "learn_troubleshoot",
    ),
    SourceSpec(
        f"{_LEARN}/troubleshoot/azure/virtual-machines/windows/"
        "move-resources-resource-type-not-supported",
        "Azure resource move fails - resource type not supported",
        "learn_troubleshoot",
    ),
    SourceSpec(
        f"{_LEARN}/troubleshoot/azure/site-recovery/getting-started/"
        "unsupported-features-and-platforms-post-upgrade",
        "Unsupported Features and Platforms post upgrade to Azure Recovery Services Scout 8.0.1",
        "learn_troubleshoot",
    ),
    SourceSpec(
        f"{_LEARN}/azure/aks/quotas-skus-regions",
        "Limits for resources, SKUs, and regions in Azure Kubernetes Service (AKS)",
        "learn_docs",
    ),
    SourceSpec(
        f"{_LEARN}/azure/azure-functions/functions-scale",
        "Azure Functions Scale and Hosting",
        "learn_docs",
    ),
    SourceSpec(
        "https://github.com/MicrosoftDocs/azure-stack-docs/blob/main/azure-local/known-issues.md",
        "Known issues in Azure Local",
        "github_docs_repo",
    ),
    SourceSpec(
        f"{_ACR}/790",
        "credentialSets does not support creation of 'UserAssigned' resource identity",
        "github_repo_issue",
    ),
    SourceSpec(f"{_ACR}/381", "Roadmap: Anonymous Pull", "github_repo_issue"),
    SourceSpec(
        f"{_ACA}/801",
        "Container App/Container App Environment outbound IP limitations",
        "github_repo_issue",
    ),
    SourceSpec(
        f"{_ACA}/611",
        "Feature Request: Binding to Static (reserved) Public IP Address",
        "github_repo_issue",
    ),
    SourceSpec(
        f"{_ACA}/488",
        "ContainerApps: tokenStore is documented but not supported",
        "github_repo_issue",
    ),
    SourceSpec(
        f"{_ACA}/1151",
        "Opentelemetry metrics are not supported in AppInsights",
        "github_repo_issue",
    ),
)


def normalize_url(raw: str) -> str:
    """Trim whitespace and drop the fragment; require https, a host and no credentials.

    Rebuilding the URL also lowercases the scheme and drops an empty ``?``; nothing else changes.
    """
    candidate = raw.strip()
    if not candidate:
        raise SourceListError("URL is blank.")
    try:
        parts = urlsplit(candidate)
        hostname = parts.hostname
        has_credentials = parts.username is not None or parts.password is not None
    except ValueError as error:
        raise SourceListError(f"URL is malformed: {candidate}") from error
    if parts.scheme != "https":
        raise SourceListError(f"URL must use https: {candidate}")
    if not hostname:
        raise SourceListError(f"URL has no host: {candidate}")
    if has_credentials:
        raise SourceListError("URL must not contain credentials.")
    return urlunsplit(parts._replace(fragment=""))


def validate_source_type(value: str) -> str:
    if value not in SOURCE_TYPES:
        raise SourceListError(f"Unknown source type {value!r}; allowed: {', '.join(SOURCE_TYPES)}.")
    return value


def _validate_title(value: str, url: str) -> str:
    title = value.strip()
    if not title:
        raise SourceListError(f"Title is blank: {url}")
    return title


def _insert(session: Session, url: str, title: str, source_type: str, origin: str) -> bool:
    """Insert one entry unless its URL is listed; True when a row was inserted."""
    inserted = session.scalar(
        insert(RefreshSource)
        .values(url=url, title=title, source_type=source_type, origin=origin)
        .on_conflict_do_nothing(index_elements=[RefreshSource.url])
        .returning(RefreshSource.url)
    )
    return inserted is not None


def list_sources(session: Session) -> list[RefreshSource]:
    with session.begin():
        return list(session.scalars(select(RefreshSource).order_by(RefreshSource.url)).all())


def get_source(session: Session, url: str) -> RefreshSource | None:
    """Return the entry listed under the normalized URL, or None. Never writes."""
    normalized = normalize_url(url)
    with session.begin():
        return session.scalar(select(RefreshSource).where(RefreshSource.url == normalized))


def seed_sources(session: Session, poc: Sequence[SourceSpec] = POC_SOURCES) -> SeedResult:
    """Add POC sources, then every ``sources`` URL not yet listed. Never overwrites an entry."""
    candidates: dict[str, tuple[str, str, str]] = {}
    skipped: list[str] = []
    with session.begin():
        for spec in poc:
            url = normalize_url(spec.url)
            candidates.setdefault(
                url,
                (spec.title, validate_source_type(spec.source_type), SourceOrigin.POC_REPORT.value),
            )
        rows = session.execute(
            select(Source.url, Source.title, Source.source_type).order_by(Source.url)
        ).all()
        for raw_url, raw_title, raw_type in rows:
            try:
                url = normalize_url(raw_url)
                title = _validate_title(raw_title, url)
                source_type = validate_source_type(raw_type)
            except SourceListError as error:
                skipped.append(str(error))
                continue
            candidates.setdefault(url, (title, source_type, SourceOrigin.EXISTING_RECORD.value))

        added = sum(
            _insert(session, url, title, source_type, origin)
            for url, (title, source_type, origin) in candidates.items()
        )
    return SeedResult(added=added, already_listed=len(candidates) - added, skipped=tuple(skipped))


def add_source(session: Session, url: str, title: str, source_type: str) -> bool:
    """Add an operator entry; False when the URL is already listed (no change)."""
    normalized = normalize_url(url)
    clean_title = _validate_title(title, normalized)
    validate_source_type(source_type)
    with session.begin():
        return _insert(session, normalized, clean_title, source_type, SourceOrigin.OPERATOR.value)


def remove_source(session: Session, url: str) -> bool:
    """Delete an entry by normalized URL; False when none matched."""
    normalized = normalize_url(url)
    with session.begin():
        removed = session.scalar(
            delete(RefreshSource)
            .where(RefreshSource.url == normalized)
            .returning(RefreshSource.url)
        )
    return removed is not None
