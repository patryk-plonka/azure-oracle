"""Source list: validation (no DB) and operations against PostgreSQL (needs TEST_DATABASE_URL)."""

import re
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from models import Limitation, Source
from refresh.models import SOURCE_TYPES, RefreshSource
from refresh.sources import (
    POC_SOURCES,
    SeedResult,
    SourceListError,
    add_source,
    get_source,
    list_sources,
    normalize_url,
    remove_source,
    seed_sources,
    validate_source_type,
)
from tests.conftest import REFRESH_FORBIDDEN_TABLES, WRITE_TARGET

EXTRA_URL = "https://learn.microsoft.com/en-us/azure/container-apps/quotas"
EXTRA_TITLE = "Container Apps quotas"

# ------- Validation (no database) -------


def test_normalize_url_trims_and_drops_fragment() -> None:
    assert normalize_url("  https://example.com/a/b?x=1#frag \n") == "https://example.com/a/b?x=1"


def test_normalize_url_keeps_everything_else_verbatim() -> None:
    assert normalize_url("https://Example.com/Path/") == "https://Example.com/Path/"


@pytest.mark.parametrize(
    "raw",
    [
        "http://example.com/a",
        "ftp://example.com/a",
        "/relative/path",
        "https:///no-host",
        "  ",
        "",
        "https://[::1",
    ],
)
def test_normalize_url_rejects_unusable_urls(raw: str) -> None:
    with pytest.raises(SourceListError):
        normalize_url(raw)


def test_normalize_url_rejects_credentials_without_echoing_them() -> None:
    with pytest.raises(SourceListError) as raised:
        normalize_url("https://user:s3cret@example.com/page")
    assert "s3cret" not in str(raised.value)


def test_validate_source_type() -> None:
    for value in SOURCE_TYPES:
        assert validate_source_type(value) == value
    with pytest.raises(SourceListError, match="Unknown source type"):
        validate_source_type("blog_post")


def test_poc_sources_are_fifteen_unique_valid_entries() -> None:
    urls = [normalize_url(spec.url) for spec in POC_SOURCES]
    assert len(urls) == 15
    assert len(set(urls)) == 15
    assert all(spec.url == url for spec, url in zip(POC_SOURCES, urls, strict=True))
    assert all(spec.source_type in SOURCE_TYPES for spec in POC_SOURCES)
    assert all(spec.title.strip() for spec in POC_SOURCES)


def test_add_source_validates_before_touching_the_session() -> None:
    session = Session()  # unbound: any database access would fail
    with pytest.raises(SourceListError):
        add_source(session, "ftp://x", "t", "learn_docs")
    with pytest.raises(SourceListError):
        add_source(session, "https://x.example", "t", "blog_post")
    with pytest.raises(SourceListError, match="Title is blank"):
        add_source(session, "https://x.example", "   ", "learn_docs")
    with pytest.raises(SourceListError):
        remove_source(session, "not a url")


# ------- Operations (PostgreSQL) -------


@pytest.fixture
def session_factory(clean_test_database: Engine) -> Callable[[], Session]:
    return sessionmaker(bind=clean_test_database, expire_on_commit=False)


def _listed(factory: Callable[[], Session]) -> dict[str, RefreshSource]:
    with factory() as session:
        return {row.url: row for row in list_sources(session)}


def _seed(factory: Callable[[], Session]) -> SeedResult:
    with factory() as session:
        return seed_sources(session)


def _add_record_source(
    factory: Callable[[], Session], url: str, title: str, source_type: str
) -> None:
    with factory() as session, session.begin():
        source = Source(id=uuid4(), url=url, title=title, source_type=source_type)
        session.add(source)
        session.flush()
        session.add(
            Limitation(
                id=f"rec-{uuid4().hex[:12]}",
                source_id=source.id,
                service="Azure Container Apps",
                support_status="unsupported",
                limitation_type="quota",
                quote="A quote.",
                confidence="high",
                verification_state="verified",
                verified_at=datetime(2026, 12, 1, tzinfo=UTC),
            )
        )


def _seed_record_sources_with_poc_and_extra(factory: Callable[[], Session]) -> None:
    for spec in POC_SOURCES:
        _add_record_source(factory, spec.url, spec.title, spec.source_type)
    _add_record_source(factory, EXTRA_URL, EXTRA_TITLE, "learn_docs")


def _limitation_data(
    factory: Callable[[], Session],
) -> tuple[list[tuple[str, str, str, str]], list[str]]:
    with factory() as session:
        sources = [
            (str(s.id), s.url, s.title, s.source_type)
            for s in session.scalars(select(Source).order_by(Source.url))
        ]
        limitations = list(session.scalars(select(Limitation.id).order_by(Limitation.id)))
    return sources, limitations


def test_seed_on_empty_database_adds_poc_sources_once(
    session_factory: Callable[[], Session],
) -> None:
    assert _seed(session_factory) == SeedResult(added=15, already_listed=0, skipped=())
    listed = _listed(session_factory)
    assert set(listed) == {spec.url for spec in POC_SOURCES}
    assert {row.origin for row in listed.values()} == {"poc_report"}

    assert _seed(session_factory) == SeedResult(added=0, already_listed=15, skipped=())
    assert len(_listed(session_factory)) == 15


def test_seed_adds_existing_record_urls_without_changing_limitation_data(
    session_factory: Callable[[], Session],
) -> None:
    _seed_record_sources_with_poc_and_extra(session_factory)
    before = _limitation_data(session_factory)

    assert _seed(session_factory) == SeedResult(added=16, already_listed=0, skipped=())

    listed = _listed(session_factory)
    assert len(listed) == 16
    extra = listed[EXTRA_URL]
    assert (extra.origin, extra.title, extra.source_type) == (
        "existing_record",
        EXTRA_TITLE,
        "learn_docs",
    )
    assert {listed[spec.url].origin for spec in POC_SOURCES} == {"poc_report"}
    assert _limitation_data(session_factory) == before

    assert _seed(session_factory) == SeedResult(added=0, already_listed=16, skipped=())


def test_seed_skips_invalid_record_sources(session_factory: Callable[[], Session]) -> None:
    _add_record_source(session_factory, "http://insecure.example/page", "Insecure", "learn_docs")
    _add_record_source(session_factory, "https://ok.example/blog", "A blog", "blog_post")
    _add_record_source(session_factory, "https://ok.example/blank", "   ", "learn_docs")
    _add_record_source(session_factory, "https://[::1", "Malformed", "learn_docs")

    result = _seed(session_factory)

    assert (result.added, result.already_listed) == (15, 0)
    assert len(result.skipped) == 4
    assert any("malformed" in reason for reason in result.skipped)
    assert any("http://insecure.example/page" in reason for reason in result.skipped)
    assert any("blog_post" in reason for reason in result.skipped)
    assert any("https://ok.example/blank" in reason for reason in result.skipped)
    listed = _listed(session_factory)
    assert "http://insecure.example/page" not in listed
    assert "https://ok.example/blog" not in listed
    assert "https://ok.example/blank" not in listed


def test_seed_never_overwrites_operator_edits(session_factory: Callable[[], Session]) -> None:
    poc_url = POC_SOURCES[0].url
    with session_factory() as session:
        assert add_source(session, poc_url, "Operator title", "learn_troubleshoot")
    _add_record_source(session_factory, EXTRA_URL, EXTRA_TITLE, "learn_docs")
    _seed(session_factory)
    with session_factory() as session, session.begin():
        session.execute(
            update(RefreshSource)
            .where(RefreshSource.url == EXTRA_URL)
            .values(title="Renamed by operator")
        )

    result = _seed(session_factory)

    assert (result.added, result.already_listed) == (0, 16)
    listed = _listed(session_factory)
    assert (listed[poc_url].title, listed[poc_url].source_type, listed[poc_url].origin) == (
        "Operator title",
        "learn_troubleshoot",
        "operator",
    )
    assert listed[EXTRA_URL].title == "Renamed by operator"


def test_add_source(session_factory: Callable[[], Session]) -> None:
    url = "https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans"
    with session_factory() as session:
        assert add_source(session, f"  {url}#limits ", "  App Service plans ", "learn_docs")
        assert not add_source(session, url, "Other title", "learn_docs")
        assert not add_source(session, f"{url}#other", "Other title", "learn_docs")
        assert not add_source(session, f"\t{url}\n", "Other title", "learn_docs")
        with pytest.raises(SourceListError):
            add_source(session, "http://example.com", "t", "learn_docs")
        with pytest.raises(SourceListError):
            add_source(session, url, "t", "blog_post")

    listed = _listed(session_factory)
    assert list(listed) == [url]
    assert (listed[url].title, listed[url].origin) == ("App Service plans", "operator")


def test_get_source_finds_a_listed_entry_without_writing(
    session_factory: Callable[[], Session], captured_sql: list[str]
) -> None:
    spec = POC_SOURCES[1]
    _seed(session_factory)
    before = _limitation_data(session_factory)
    captured_sql.clear()

    with session_factory() as session:
        for url in (spec.url, f" {spec.url}#known-issues "):
            entry = get_source(session, url)
            assert entry is not None
            assert (entry.url, entry.title, entry.source_type) == (
                spec.url,
                spec.title,
                spec.source_type,
            )
        assert get_source(session, "https://unlisted.example/page") is None
        with pytest.raises(SourceListError):
            get_source(session, spec.url.replace("https://", "http://"))

    assert len(captured_sql) == 3
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in captured_sql)
    assert _limitation_data(session_factory) == before
    assert len(_listed(session_factory)) == 15


def test_remove_source_leaves_limitation_data(session_factory: Callable[[], Session]) -> None:
    _seed_record_sources_with_poc_and_extra(session_factory)
    _seed(session_factory)
    before = _limitation_data(session_factory)

    with session_factory() as session:
        assert remove_source(session, f" {EXTRA_URL}#section ")
        assert not remove_source(session, EXTRA_URL)
        assert not remove_source(session, "https://unknown.example/page")

    assert EXTRA_URL not in _listed(session_factory)
    assert len(_listed(session_factory)) == 15
    assert _limitation_data(session_factory) == before


def test_runtime_write_boundary_touches_only_refresh_sources(
    session_factory: Callable[[], Session], captured_sql: list[str]
) -> None:
    _seed_record_sources_with_poc_and_extra(session_factory)
    captured_sql.clear()  # fixture data setup is not the workflow

    _seed(session_factory)
    with session_factory() as session:
        add_source(session, "https://ok.example/new", "New", "learn_docs")
        list_sources(session)
        remove_source(session, "https://ok.example/new")

    assert captured_sql, "no SQL captured"
    for statement in captured_sql:
        lowered = statement.lower()
        for table in REFRESH_FORBIDDEN_TABLES:
            assert not re.search(rf"\b{table}\b", lowered), (table, statement)
        if re.search(r"\bsources\b", lowered):
            assert lowered.lstrip().startswith("select"), statement
        assert not re.search(r"\blimitations\b", lowered), statement
    written = {match.lower() for s in captured_sql for match in WRITE_TARGET.findall(s)}
    assert written == {"refresh_sources"}
