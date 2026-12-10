"""Tests for guide-routing and /now/ projection in tools/build-site.py.

Covers: shared-chrome contract validation and projection, frontmatter parsing,
guide-metadata stripping, slug-override routing, alias redirect-stub generation,
docs/guides/ exclusion, generation's independence from the marketing
design-token file, the released-changelog Highlights projection that feeds
the public `/now/` route, and the blank-line separation of every heading in
`docs/product/changelog.md`.
"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

# build-site.py uses a hyphen, so plain `import build_site` won't work.
_SCRIPT = Path(__file__).resolve().parent / "build-site.py"
_spec = importlib.util.spec_from_file_location("build_site", _SCRIPT)
build_site = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
sys.modules["build_site"] = build_site
_spec.loader.exec_module(build_site)  # type: ignore[union-attr]

SITE_BASE = "/agent-ready-repo/docs"

_APPROVED_SHARED_CHROME_HEADER = (
    "how-it-works", "use-cases", "catalogue", "now", "docs", "try-the-build-loop",
)
_APPROVED_SHARED_CHROME_DOCS_BAND = (
    "product", "how-it-works", "use-cases", "catalogue", "now", "docs",
)
_APPROVED_SHARED_CHROME_DOCS_PRODUCT_NAVIGATION = (
    "product-home", "how-it-works", "use-cases", "catalogue", "now",
)
_APPROVED_SHARED_CHROME_GROUPS = (
    (
        "product",
        "Product",
        ("how-it-works", "use-cases", "catalogue", "packs", "journeys"),
    ),
    (
        "docs",
        "Docs",
        ("get-started", "install", "three-loops", "all-docs"),
    ),
    (
        "project",
        "Project",
        ("now", "changelog", "contributing", "claude-plugins", "github", "pypi"),
    ),
)
_APPROVED_SHARED_CHROME_DESTINATIONS = {
    "product": ("Product", "/", "internal"),
    "product-home": ("Product home", "/", "internal"),
    "how-it-works": ("How it works", "/#the-model", "internal"),
    "use-cases": ("Use cases", "/#use-cases", "internal"),
    "catalogue": ("Catalogue", "/catalogue/", "internal"),
    "now": ("Now", "/now/", "internal"),
    "docs": ("Docs", "/docs/", "internal"),
    "try-the-build-loop": ("Try the build loop", "/#install", "internal"),
    "packs": ("Packs", "/packs/", "internal"),
    "journeys": ("Journeys", "/journeys/", "internal"),
    "get-started": ("Get started", "/docs/getting-started/", "internal"),
    "install": ("Install", "/docs/guides/_shared/how-to/install-agentbundle/", "internal"),
    "three-loops": ("The operating model", "/docs/guides/_shared/explanation/the-operating-model/", "internal"),
    "all-docs": ("All docs", "/docs/", "internal"),
    "changelog": ("Changelog", "/docs/changelog/", "internal"),
    "contributing": ("Contributing", "/docs/contributing/", "internal"),
    "claude-plugins": ("Claude plugins", "/plugins/", "internal"),
    "github": ("GitHub", "https://github.com/eugenelim/agent-ready-repo", "external"),
    "pypi": ("PyPI", "https://pypi.org/project/agentbundle/", "external"),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_guide(tmp_path: Path, rel: str, content: str) -> tuple[Path, Path]:
    """Create a guide source file and return (guide_src, guides_root)."""
    guides_root = tmp_path / "guides"
    src = guides_root / rel
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(content, encoding="utf-8")
    return src, guides_root


def _shared_chrome_fixture() -> dict:
    """Return a fresh copy of the approved site.toml shared-chrome contract."""
    return copy.deepcopy(
        build_site.load_shared_chrome_contract(
            Path(__file__).resolve().parent.parent / "site.toml"
        )
    )


def _assert_shared_chrome_rejected(contract: dict, expected: str) -> None:
    """Assert validation fails before it can return renderer projection data."""
    try:
        build_site.project_shared_chrome(contract)
    except ValueError as exc:
        assert expected in str(exc), str(exc)
    else:  # pragma: no cover - the raise below is the failure report
        raise AssertionError(f"shared chrome contract unexpectedly projected: {contract!r}")


def _link(destination_id: str, label: str, target: str, kind: str) -> dict:
    return {"id": destination_id, "label": label, "target": target, "kind": kind}


# STUB: AC1 — build-site calls the parser owned by tools/changelog.py
def test_build_site_uses_shared_changelog_parser() -> None:
    owner = Path(build_site.parse_changelog_releases.__code__.co_filename)
    assert owner.name == "changelog.py"


# ---------------------------------------------------------------------------
# Shared chrome contract — T1 of spec/site-shared-chrome
# ---------------------------------------------------------------------------

def test_shared_chrome_contract_anchor_matches_approved_vocabulary():
    """Pin the approved IA vocabulary outside the renderer-neutral source."""
    contract = _shared_chrome_fixture()

    assert tuple(contract["header"]) == _APPROVED_SHARED_CHROME_HEADER
    assert tuple(contract["docs_band"]) == _APPROVED_SHARED_CHROME_DOCS_BAND
    assert (
        tuple(contract["docs_product_navigation"])
        == _APPROVED_SHARED_CHROME_DOCS_PRODUCT_NAVIGATION
    )
    assert tuple(
        (group["id"], group["label"], tuple(group["destinations"]))
        for group in contract["groups"]
    ) == _APPROVED_SHARED_CHROME_GROUPS
    assert {
        destination["id"]: (
            destination["label"], destination["target"], destination["kind"]
        )
        for destination in contract["destinations"]
    } == _APPROVED_SHARED_CHROME_DESTINATIONS


def _expected_renderer_projection(contract: dict) -> dict:
    """Build projection expectations from the source contract, not a second taxonomy."""
    destinations = {
        destination["id"]: _link(
            destination["id"],
            destination["label"],
            destination["target"],
            destination["kind"],
        )
        for destination in contract["destinations"]
    }
    return {
        "header": [
            destinations[destination_id] for destination_id in contract["header"]
        ],
        "footer": [
            {
                "id": group["id"],
                "label": group["label"],
                "destinations": [
                    destinations[destination_id]
                    for destination_id in group["destinations"]
                ],
            }
            for group in contract["groups"]
        ],
    }


def _expected_docs_renderer_projection(contract: dict) -> dict:
    """Build docs expectations from the source's docs-specific ordered lists."""
    destinations = {
        destination["id"]: _link(
            destination["id"],
            destination["label"],
            destination["target"],
            destination["kind"],
        )
        for destination in contract["destinations"]
    }
    return {
        "product_orientation_band": [
            destinations[destination_id]
            for destination_id in contract["docs_band"]
        ],
        "product_navigation": [
            destinations[destination_id]
            for destination_id in contract["docs_product_navigation"]
        ],
        "footer": _expected_renderer_projection(contract)["footer"],
    }


def test_shared_chrome_projects_independently_allocated_renderer_data():
    """Renderers receive their own ordered, separately allocated projection data."""
    contract = _shared_chrome_fixture()
    marketing_expected = _expected_renderer_projection(contract)
    docs_expected = _expected_docs_renderer_projection(contract)

    first = build_site.project_shared_chrome(contract)
    second = build_site.project_shared_chrome(contract)
    assert first == second == {"marketing": marketing_expected, "docs": docs_expected}
    assert first["marketing"] is not first["docs"]
    assert first["marketing"]["header"] is not first["docs"]["product_orientation_band"]
    assert first["marketing"]["footer"] is not first["docs"]["footer"]

    first["marketing"]["header"][0]["label"] = "Changed only in marketing"
    assert first["docs"]["product_orientation_band"][1]["label"] == "How it works"


def test_marketing_shared_chrome_projection_writes_the_marketing_contract(tmp_path):
    """The pre-build marketing input contains no docs renderer projection."""
    output = tmp_path / "shared-chrome.generated.json"
    contract = _shared_chrome_fixture()

    payload = build_site.generate_marketing_shared_chrome_projection(contract, output)

    assert json.loads(output.read_text(encoding="utf-8")) == payload
    assert payload == build_site.project_shared_chrome(contract)["marketing"]
    assert "product_orientation_band" not in payload


def test_marketing_shared_chrome_projection_dry_run_does_not_write(tmp_path):
    """Dry runs calculate the marketing projection without changing its input file."""
    output = tmp_path / "shared-chrome.generated.json"

    build_site.generate_marketing_shared_chrome_projection(
        _shared_chrome_fixture(), output, dry_run=True
    )

    assert not output.exists()


def test_marketing_shared_chrome_projection_rejects_a_seeded_stale_literal(tmp_path):
    """AC1 guard: hand-edited renderer input cannot drift from the sole source."""
    output = tmp_path / "shared-chrome.generated.json"
    contract = _shared_chrome_fixture()
    payload = build_site.generate_marketing_shared_chrome_projection(contract, output)
    payload["header"][0]["label"] = "Stale marketing literal"
    output.write_text(json.dumps(payload), encoding="utf-8")

    try:
        build_site.assert_marketing_shared_chrome_projection_current(contract, output)
    except ValueError as exc:
        assert "is stale" in str(exc)
    else:  # pragma: no cover - the raise below is the failure report
        raise AssertionError("a stale marketing shared-chrome literal passed consistency")


def test_docs_shared_chrome_projection_writes_only_the_docs_contract(tmp_path):
    """The post-web-build docs input has no marketing header projection."""
    output = tmp_path / "shared-chrome.generated.json"
    contract = _shared_chrome_fixture()

    payload = build_site.generate_docs_shared_chrome_projection(contract, output)

    assert json.loads(output.read_text(encoding="utf-8")) == payload
    assert payload == build_site.project_shared_chrome(contract)["docs"]
    assert "header" not in payload


def test_docs_shared_chrome_projection_dry_run_does_not_write(tmp_path):
    """Dry runs calculate the docs projection without changing its input file."""
    output = tmp_path / "shared-chrome.generated.json"

    build_site.generate_docs_shared_chrome_projection(
        _shared_chrome_fixture(), output, dry_run=True
    )

    assert not output.exists()


def test_docs_shared_chrome_projection_rejects_a_seeded_stale_literal(tmp_path):
    """AC1 guard: hand-edited docs input cannot drift from the sole source."""
    output = tmp_path / "shared-chrome.generated.json"
    contract = _shared_chrome_fixture()
    payload = build_site.generate_docs_shared_chrome_projection(contract, output)
    payload["product_orientation_band"][0]["label"] = "Stale docs literal"
    output.write_text(json.dumps(payload), encoding="utf-8")

    try:
        build_site.assert_docs_shared_chrome_projection_current(contract, output)
    except ValueError as exc:
        assert "is stale" in str(exc)
    else:  # pragma: no cover - the raise below is the failure report
        raise AssertionError("a stale docs shared-chrome literal passed consistency")


def test_shared_chrome_rejects_duplicate_destination_ids():
    contract = _shared_chrome_fixture()
    duplicate = copy.deepcopy(
        next(
            destination
            for destination in contract["destinations"]
            if destination["id"] == "how-it-works"
        )
    )
    contract["destinations"].append(duplicate)

    _assert_shared_chrome_rejected(contract, "duplicate destination ID 'how-it-works'")


def test_shared_chrome_rejects_duplicate_group_ids():
    contract = _shared_chrome_fixture()
    duplicate = copy.deepcopy(contract["groups"][0])
    contract["groups"].append(duplicate)

    _assert_shared_chrome_rejected(contract, "duplicate group ID 'product'")


def test_shared_chrome_rejects_missing_group_members():
    contract = _shared_chrome_fixture()
    contract["groups"][0]["destinations"][-1] = "missing-journeys"

    _assert_shared_chrome_rejected(contract, "destination 'missing-journeys'")


def test_shared_chrome_rejects_a_group_repeating_a_member():
    contract = _shared_chrome_fixture()
    contract["groups"][0]["destinations"].append("how-it-works")

    _assert_shared_chrome_rejected(contract, "group 'product' repeats destination 'how-it-works'")


def test_shared_chrome_rejects_a_group_listing_a_destination_from_another_group():
    contract = _shared_chrome_fixture()
    contract["groups"][0]["destinations"][-1] = "all-docs"

    _assert_shared_chrome_rejected(
        contract,
        "destination 'all-docs' references group 'docs', not 'product'",
    )


def test_shared_chrome_rejects_a_destination_omitted_from_its_declared_group():
    contract = _shared_chrome_fixture()
    contract["groups"][0]["destinations"].pop(0)

    _assert_shared_chrome_rejected(
        contract,
        "destination 'how-it-works' references group 'product' but is missing",
    )


def test_shared_chrome_rejects_destination_referencing_a_missing_group():
    contract = _shared_chrome_fixture()
    contract["groups"].pop(0)

    _assert_shared_chrome_rejected(contract, "destination 'how-it-works' references missing group 'product'")


def test_shared_chrome_rejects_unsupported_target_kinds():
    contract = _shared_chrome_fixture()
    next(
        destination
        for destination in contract["destinations"]
        if destination["id"] == "how-it-works"
    )["kind"] = "mailto"

    _assert_shared_chrome_rejected(contract, "destination 'how-it-works' has unsupported kind 'mailto'")


def test_shared_chrome_rejects_invalid_internal_target_shapes():
    invalid_targets = {
        "https://example.test/": "expected a root-relative target",
        "//example.test/": "protocol-relative targets are not allowed",
        "/docs\\getting-started/": "backslashes are not allowed",
        "/docs/../getting-started/": "parent-directory segments are not allowed",
        "/docs/has space/": "whitespace is not allowed",
        "/#": "fragment must be non-empty",
        "/docs/getting-started": "expected a '/'-terminated path or '#fragment' form",
    }
    for target, expected in invalid_targets.items():
        contract = _shared_chrome_fixture()
        contract["destinations"][0]["target"] = target

        _assert_shared_chrome_rejected(contract, expected)


def test_shared_chrome_rejects_header_references_and_duplicates():
    contract = _shared_chrome_fixture()
    contract["header"][0] = "missing-destination"

    _assert_shared_chrome_rejected(contract, "header references missing destination 'missing-destination'")

    contract = _shared_chrome_fixture()
    contract["header"][1] = "how-it-works"

    _assert_shared_chrome_rejected(contract, "header repeats destination 'how-it-works'")


def test_shared_chrome_rejects_invalid_docs_band_entries():
    contract = _shared_chrome_fixture()
    contract["docs_band"] = "product"

    _assert_shared_chrome_rejected(
        contract,
        "site.toml shared_chrome.docs_band must be an ordered destination ID array",
    )

    contract = _shared_chrome_fixture()
    contract["docs_band"][0] = ""

    _assert_shared_chrome_rejected(
        contract,
        "shared chrome docs_band has invalid 'docs_band'",
    )

    contract = _shared_chrome_fixture()
    contract["docs_band"][0] = "missing-destination"

    _assert_shared_chrome_rejected(
        contract,
        "docs_band references missing destination 'missing-destination'",
    )

    contract = _shared_chrome_fixture()
    contract["docs_band"][1] = "product"

    _assert_shared_chrome_rejected(
        contract,
        "docs_band repeats destination 'product'",
    )


def test_shared_chrome_rejects_invalid_docs_product_navigation_entries():
    contract = _shared_chrome_fixture()
    contract["docs_product_navigation"] = "product-home"

    _assert_shared_chrome_rejected(
        contract,
        "site.toml shared_chrome.docs_product_navigation must be an ordered destination ID array",
    )

    contract = _shared_chrome_fixture()
    contract["docs_product_navigation"][0] = ""

    _assert_shared_chrome_rejected(
        contract,
        "shared chrome docs_product_navigation has invalid 'docs_product_navigation'",
    )

    contract = _shared_chrome_fixture()
    contract["docs_product_navigation"][0] = "missing-destination"

    _assert_shared_chrome_rejected(
        contract,
        "docs_product_navigation references missing destination 'missing-destination'",
    )

    contract = _shared_chrome_fixture()
    contract["docs_product_navigation"][1] = "product-home"

    _assert_shared_chrome_rejected(
        contract,
        "docs_product_navigation repeats destination 'product-home'",
    )


def test_shared_chrome_rejects_presentation_and_state_fields():
    contract = _shared_chrome_fixture()
    contract["state"] = "renderer-owned"
    _assert_shared_chrome_rejected(contract, "contract has unsupported field 'state'")

    contract = _shared_chrome_fixture()
    next(
        destination
        for destination in contract["destinations"]
        if destination["id"] == "how-it-works"
    )["breakpoint"] = "renderer-owned"
    _assert_shared_chrome_rejected(
        contract,
        "destination 'how-it-works' has unsupported field 'breakpoint'",
    )

    contract = _shared_chrome_fixture()
    contract["groups"][0]["state"] = "renderer-owned"
    _assert_shared_chrome_rejected(contract, "group 'product' has unsupported field 'state'")

    contract = _shared_chrome_fixture()
    contract["unexpected"] = "renderer-owned"
    _assert_shared_chrome_rejected(contract, "contract has unsupported field 'unexpected'")


def test_journeys_only_validates_shared_chrome_before_projection(monkeypatch):
    """A malformed contract blocks journeys-only projections before they run."""
    def fail_validation(_site_toml: Path) -> None:
        raise ValueError("invalid shared chrome")

    def unexpected_projection(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("journeys-only projection ran before shared-chrome validation")

    monkeypatch.setattr(build_site, "load_shared_chrome_contract", fail_validation)
    monkeypatch.setattr(build_site, "sync_pack_journeys", unexpected_projection)
    monkeypatch.setattr(
        build_site, "generate_marketing_shared_chrome_projection", unexpected_projection
    )
    monkeypatch.setattr(build_site, "_report_now_projection", unexpected_projection)
    monkeypatch.setattr(sys, "argv", ["build-site.py", "--journeys-only"])

    try:
        build_site.main()
    except ValueError as exc:
        assert str(exc) == "invalid shared chrome"
    else:  # pragma: no cover - the raise below is the failure report
        raise AssertionError("journeys-only build unexpectedly projected invalid shared chrome")


def test_journeys_only_emits_marketing_shared_chrome_before_the_web_build(monkeypatch):
    """The pre-web-build path emits the generated marketing renderer input."""
    contract = _shared_chrome_fixture()
    calls: list[tuple[str, object]] = []

    monkeypatch.setattr(build_site, "load_shared_chrome_contract", lambda _path: contract)
    monkeypatch.setattr(build_site, "sync_pack_journeys", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr(
        build_site,
        "generate_marketing_shared_chrome_projection",
        lambda received, **kwargs: calls.append(("shared_chrome", (received, kwargs))),
    )
    monkeypatch.setattr(
        build_site,
        "generate_docs_shared_chrome_projection",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("journeys-only must not emit the post-web docs input")
        ),
    )
    monkeypatch.setattr(
        build_site,
        "_report_now_projection",
        lambda *_args, **_kwargs: calls.append(("now", None)),
    )
    monkeypatch.setattr(sys, "argv", ["build-site.py", "--journeys-only", "--dry-run"])

    build_site.main()

    assert calls == [
        ("shared_chrome", (contract, {"dry_run": True})),
        ("now", None),
    ]


# ---------------------------------------------------------------------------
# 1 — slug override changes the output path
# ---------------------------------------------------------------------------

def test_slug_override_changes_output_path(tmp_path):
    src, guides_root = _make_guide(tmp_path, "product-documentation/getting-started.md", """\
---
title: "Getting Started"
summary: "Learn the basics."
pack: product-documentation
kind: tutorial
slug: guides/product-documentation/how-to/getting-started
---

Content here.
""")
    site_docs = tmp_path / "docs"
    site_docs.mkdir()

    # Default: site_docs/guides/product-documentation/getting-started.md
    # Slug-override: site_docs/guides/product-documentation/how-to/getting-started.md
    build_site.mirror_guides(guides_root, site_docs, dry_run=False)

    overridden = site_docs / "guides" / "product-documentation" / "how-to" / "getting-started.md"
    default = site_docs / "guides" / "product-documentation" / "getting-started.md"

    assert overridden.exists(), f"Expected file at overridden path {overridden}"
    assert not default.exists(), "Default path should not exist when slug is overridden"


# ---------------------------------------------------------------------------
# 2 — alias generates a meta-refresh redirect stub
# ---------------------------------------------------------------------------

def test_alias_generates_redirect_stub(tmp_path):
    src, guides_root = _make_guide(tmp_path, "product-documentation/new-guide.md", """\
---
title: "New Guide"
summary: "Useful."
pack: product-documentation
kind: how-to
slug: guides/product-documentation/new-guide
aliases:
  - guides/product-documentation/old-guide
---

Content.
""")
    site_docs = tmp_path / "docs"
    site_docs.mkdir()

    build_site.mirror_guides(guides_root, site_docs, dry_run=False)

    stub = site_docs / "guides" / "product-documentation" / "old-guide.md"
    assert stub.exists(), f"Expected redirect stub at {stub}"
    content = stub.read_text(encoding="utf-8")
    assert "meta http-equiv" in content.lower() or "refresh" in content.lower(), \
        "Redirect stub should contain meta-refresh"
    assert "new-guide" in content, "Redirect stub should point to canonical slug"


# ---------------------------------------------------------------------------
# 3 — guide-metadata fields are stripped from output
# ---------------------------------------------------------------------------

def test_guide_metadata_stripped_from_output(tmp_path):
    # Include slug: and aliases: so the test pins that they are also stripped.
    # slug: guides/core/my-guide keeps the output path identical to the default.
    src, guides_root = _make_guide(tmp_path, "core/my-guide.md", """\
---
title: "My Guide"
summary: "Summary text."
pack: core
kind: explanation
journey: core-first-run
order: 3
status: stable
slug: guides/core/my-guide
aliases:
  - guides/core/my-guide-old
---

Body content.
""")
    site_docs = tmp_path / "docs"
    site_docs.mkdir()

    build_site.mirror_guides(guides_root, site_docs, dry_run=False)

    out = site_docs / "guides" / "core" / "my-guide.md"
    assert out.exists()
    content = out.read_text(encoding="utf-8")
    # All guide-specific fields must be absent from the written file
    stripped_fields = (
        "pack:", "kind:", "summary:", "journey:", "order:", "status:", "slug:", "aliases:",
    )
    for field in stripped_fields:
        assert field not in content, (
            f"Field '{field}' should be stripped from output, but was found"
        )
    # title must be preserved
    assert "title:" in content


# ---------------------------------------------------------------------------
# 4 — file without frontmatter: title injected, content unchanged
# ---------------------------------------------------------------------------

def test_no_frontmatter_passthrough_unchanged(tmp_path):
    src, guides_root = _make_guide(tmp_path, "core/legacy.md", """\
# Legacy Guide

Some existing content without frontmatter.
""")
    site_docs = tmp_path / "docs"
    site_docs.mkdir()

    build_site.mirror_guides(guides_root, site_docs, dry_run=False)

    out = site_docs / "guides" / "core" / "legacy.md"
    assert out.exists()
    content = out.read_text(encoding="utf-8")
    # Frontmatter should have been injected
    assert content.startswith("---")
    assert "title:" in content
    # Original body content must be present
    assert "Some existing content without frontmatter." in content


# ---------------------------------------------------------------------------
# 5 — docs/guides/ is not mirrored (integration test against real repo)
# ---------------------------------------------------------------------------

def test_docs_guides_not_mirrored_from_real_guides_root(tmp_path):
    """mirror_guides(real guides/, …) must not include any docs/guides/ content."""
    guides_root = build_site.REPO_ROOT / "guides"
    docs_guides = build_site.REPO_ROOT / "docs" / "guides"

    docs_guide_files = list(docs_guides.glob("*.md"))
    assert docs_guide_files, (
        "Expected at least one .md in docs/guides/ for this assertion to be meaningful"
    )

    site_docs = tmp_path / "site"
    site_docs.mkdir()
    build_site.mirror_guides(guides_root, site_docs, dry_run=False)

    for doc in docs_guide_files:
        assert not (site_docs / "guides" / doc.name).exists(), (
            f"{doc.name} from docs/guides/ must not appear in the mirrored docs site"
        )
    # Sanity: some actual guides/ content was mirrored
    assert any(site_docs.rglob("*.md")), "Expected mirrored guides to produce at least one file"


# --------------------------------------------------------------------------
# spec/site-shared-chrome AC10 — the two renderers stay independent
# --------------------------------------------------------------------------
#
# Shared chrome means shared destination vocabulary and NOTHING else. Both
# renderers now consume the same canonical contract, which is exactly the
# condition under which someone reaches for "just import the other one's
# helper" — so the boundary needs a check rather than a convention. The
# existing marketing-token tests below cover the palette half of AC10; these
# cover source imports and the separateness of the two projected inputs.

_MARKETING_CHROME_SOURCES = (
    "web/src/components/layout/SiteNav.astro",
    "web/src/components/layout/SiteFooter.astro",
    "web/src/lib/shared-chrome.ts",
)
_DOCS_CHROME_SOURCES = (
    "docs-site/src/components/Header.astro",
    "docs-site/src/components/Sidebar.astro",
    "docs-site/src/components/Footer.astro",
    "docs-site/src/components/shared-chrome.ts",
)


# Any construct that makes one tree depend on a file in another: JS/TS imports and
# re-exports, CSS `@import`, and `url()` asset references. A named-file allowlist
# would only cover the files someone remembered, so the sweep walks both trees.
_DEPENDENCY_RE = re.compile(
    r"""(?:\bfrom\s*|\bimport\s*|\brequire\s*\(\s*|@import\s*|\burl\s*\()['"]([^'"]+)['"]"""
)
_RENDERER_TREES = (
    # (tree scanned, the other renderer's directory it may not reach into)
    ("web/src", "docs-site"),
    ("docs-site/src", "web"),
)
# The emitted-output suites deliberately read BOTH build trees to compare them;
# they are assertions about the boundary, not a crossing of it.
_CROSS_TREE_TEST_FILES = frozenset({
    "web/src/test/rendered-output.test.ts",
})


def _renderer_source_files(tree: str):
    """Every hand-written source file under a renderer tree."""
    root = _REPO_ROOT / tree
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "node_modules" in path.parts:
            continue
        if path.suffix not in {".astro", ".ts", ".tsx", ".js", ".mjs", ".css", ".json"}:
            continue
        if path.name.endswith(".generated.json"):
            continue
        yield path


def test_neither_renderer_imports_the_other_renderers_chrome():
    """AC10: no shared components, helpers, tokens, CSS, or state across renderers.

    Swept over both trees rather than a list of the files someone thought of: a
    cross-renderer `@import` in a stylesheet, or an import added to a component
    this guard never named, is the same violation as one in the chrome files.
    """
    offenders = []
    for tree, forbidden in _RENDERER_TREES:
        for path in _renderer_source_files(tree):
            relative = str(path.relative_to(_REPO_ROOT))
            if relative in _CROSS_TREE_TEST_FILES:
                continue
            for number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                for target in _DEPENDENCY_RE.findall(line):
                    # Only a path that climbs out of this tree can reach the other.
                    if ".." not in target and not target.startswith("/"):
                        continue
                    if re.search(rf"(^|/){re.escape(forbidden)}/", target):
                        offenders.append(f"{relative}:{number}: {line.strip()}")
    assert not offenders, (
        "a renderer depends on the other renderer's files: " + "; ".join(offenders)
    )


def test_the_chrome_files_this_guard_names_still_exist():
    """A stale path would silently drop a file from the AC10 sweep's spot-checks."""
    missing = [
        relative
        for relative in _MARKETING_CHROME_SOURCES + _DOCS_CHROME_SOURCES
        if not (_REPO_ROOT / relative).is_file()
    ]
    assert not missing, f"AC10 guard names files that no longer exist: {missing}"


def test_each_renderer_reads_its_own_projected_input():
    """AC10: one canonical source, two independently allocated renderer inputs."""
    # The two renderer inputs are generated, not committed, so their allocation
    # is asserted from the generator and their destinations from the manifest
    # constants. Reading the files would make this test require a prior build.
    assert (
        build_site.MARKETING_SHARED_CHROME_PROJECTION
        != build_site.DOCS_SHARED_CHROME_PROJECTION
    )

    projected = build_site.project_shared_chrome(_shared_chrome_fixture())
    marketing_payload = projected["marketing"]
    docs_payload = projected["docs"]
    # The docs projection deliberately exposes no `header`: the docs band is not
    # the marketing header, and inferring one from the other is the drift this
    # separation exists to prevent.
    assert set(marketing_payload) == {"header", "footer"}
    assert "header" not in docs_payload
    assert set(docs_payload) == {
        "product_orientation_band", "product_navigation", "footer",
    }

    # Each renderer reads its own file and only its own file.
    for relative, own, other in (
        ("web/src/components/layout/SiteFooter.astro",
         "lib/shared-chrome.generated.json", "docs-site"),
        ("docs-site/src/components/Footer.astro",
         "shared-chrome.generated.json", "web/src"),
    ):
        text = (_REPO_ROOT / relative).read_text(encoding="utf-8")
        assert own in text, f"{relative} no longer reads its own projected input"
        assert other not in text, f"{relative} reaches into the other renderer"


# --------------------------------------------------------------------------
# spec/docs-site-build-contract-hardening AC1/AC2 — no marketing-token dependency
# --------------------------------------------------------------------------
#
# These two run the generator as a SUBPROCESS inside a temp tree rather than
# calling `main()` in-process. `REPO_ROOT` is module-level and the token copy lived
# inline in `main()`, so an in-process call would read the real
# `web/src/styles/tokens.css` and write into the real
# `docs-site/src/content/docs/` — no isolation, and a dirtied worktree. Copying
# `build-site.py` plus `site.toml` into the fixture makes `REPO_ROOT` the fixture.
#
# Before this change the generator exited 1 with
# `error  web/src/styles/tokens.css missing — docs-site CSS depends on it`. That
# claim was false: `docs-site/src/styles/starlight.css` stopped importing the copied
# file, so the copy was vestigial and the hard failure was a false dependency.


def _generator_fixture(tmp_path):
    """A minimal tree where the generator can run with REPO_ROOT == tmp_path."""
    (tmp_path / "tools").mkdir()
    shutil.copy2(_SCRIPT, tmp_path / "tools" / "build-site.py")
    shutil.copy2(_SCRIPT.with_name("changelog.py"), tmp_path / "tools" / "changelog.py")
    # The field-reference generator build-site.py loads, and the two schemas it reads.
    shutil.copy2(_SCRIPT.with_name("schema_field_reference.py"),
                 tmp_path / "tools" / "schema_field_reference.py")
    (tmp_path / "contracts").mkdir()
    for schema in ("pack.schema.json", "skill.schema.json"):
        shutil.copy2(_SCRIPT.parent.parent / "contracts" / schema, tmp_path / "contracts" / schema)
    # The catalogue specification generator, the manifest loader it path-loads,
    # the manifest, every file its rows name, and the overview prose.
    repo = _SCRIPT.parent.parent
    shutil.copy2(_SCRIPT.with_name("catalogue_spec_site.py"),
                 tmp_path / "tools" / "catalogue_spec_site.py")
    # The skills catalogue generator; this tree has no skills, so its input is empty.
    shutil.copy2(_SCRIPT.with_name("skills_catalogue.py"),
                 tmp_path / "tools" / "skills_catalogue.py")
    (tmp_path / "docs-site" / "src").mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs-site" / "src" / "skills-catalogue.toml").write_text("", encoding="utf-8")
    (tmp_path / "tools" / "catalogue").mkdir()
    shutil.copy2(_SCRIPT.parent / "catalogue" / "sync_contract_inventory.py",
                 tmp_path / "tools" / "catalogue" / "sync_contract_inventory.py")
    manifest = repo / "contracts" / "catalogue-spec.toml"
    shutil.copy2(manifest, tmp_path / "contracts" / "catalogue-spec.toml")
    for row in tomllib.loads(manifest.read_text(encoding="utf-8"))["contract"]:
        dest = tmp_path / "contracts" / row["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / "contracts" / row["path"], dest)
    # Release rows are validated against their snapshot on every manifest load.
    shutil.copytree(repo / "contracts" / "releases", tmp_path / "contracts" / "releases")
    overview = tmp_path / "docs-site" / "spec-src" / "catalogue" / "overview.md"
    overview.parent.mkdir(parents=True)
    shutil.copy2(repo / "docs-site" / "spec-src" / "catalogue" / "overview.md", overview)
    real_site_toml = _SCRIPT.parent.parent / "site.toml"
    if real_site_toml.is_file():
        shutil.copy2(real_site_toml, tmp_path / "site.toml")
    # The trees the generator reads and writes. Empty is fine: this asserts the
    # token contract, not mirroring behaviour, which the tests above cover.
    for d in ("guides", "packs", "docs-site/src/content/docs", "docs-site/src/styles",
              "web/src/styles", "docs/product", "web/src/lib"):
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    # The generator refuses to run without a changelog rather than leaving the
    # marketing build to render a stale committed `/now/` projection, so the
    # fixture supplies a minimal one. Content is irrelevant here — these two
    # tests assert the design-token contract.
    (tmp_path / "docs" / "product" / "changelog.md").write_text(
        "# Changelog\n\n## [Unreleased]\n", encoding="utf-8"
    )
    # The Packs page's hand-written half; the generator appends the pack tables.
    (tmp_path / "docs-site" / "src" / "packs-page.md").write_text(
        "A pack is a set of agent workflows.\n", encoding="utf-8"
    )
    return tmp_path


def _run_generator(root):
    return subprocess.run(
        [sys.executable, str(root / "tools" / "build-site.py")],
        cwd=root, capture_output=True, text=True,
    )


def test_clean_clears_stale_spec_content_and_regenerates(tmp_path):
    """AC11: --clean removes both spec trees, then the full pass rebuilds them."""
    root = _generator_fixture(tmp_path)
    stale = [
        root / "docs-site" / "src" / "content" / "docs" / "spec" / "stale.md",
        root / "docs-site" / "public" / "spec" / "stale.json",
    ]
    for f in stale:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("stale", encoding="utf-8")
    r = subprocess.run(
        [sys.executable, str(root / "tools" / "build-site.py"), "--clean"],
        cwd=root, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert not any(f.exists() for f in stale)
    section = root / "docs-site" / "src" / "content" / "docs" / "spec" / "catalogue"
    assert (section / "draft" / "index.md").is_file()
    assert (root / "docs-site" / "public" / "spec" / "catalogue" / "index.json").is_file()


def test_generation_succeeds_without_the_marketing_token_file(tmp_path):
    """AC2: no marketing token file present, and generation still succeeds.

    This is the criterion's whole point — the previous contract exited 1 here.
    """
    root = _generator_fixture(tmp_path)
    tokens = root / "web" / "src" / "styles" / "tokens.css"
    assert not tokens.exists(), "fixture must not provide the marketing token file"
    r = _run_generator(root)
    assert r.returncode == 0, (
        "generation must not depend on the marketing token file:\n"
        + r.stdout + r.stderr
    )
    assert "tokens.css missing" not in (r.stdout + r.stderr), r.stdout + r.stderr


def test_generation_writes_no_docs_token_copy(tmp_path):
    """AC1/AC2: even WITH a marketing token file present, no copy is emitted.

    Asserted with the source present, because a test that only removes the source
    cannot distinguish "the copy was deleted" from "the copy was skipped for lack of
    input" — the mutation that reintroduces the copy would then still pass.
    """
    root = _generator_fixture(tmp_path)
    src = root / "web" / "src" / "styles" / "tokens.css"
    src.write_text(":root { --brand: #f59e0b; }\n", encoding="utf-8")
    r = _run_generator(root)
    assert r.returncode == 0, r.stdout + r.stderr
    copied = root / "docs-site" / "src" / "styles" / "tokens.css"
    assert not copied.exists(), (
        "generation must not copy marketing tokens into docs-site: the docs palette "
        "is self-contained per ADR-0085"
    )
    assert "copying design tokens" not in r.stdout, r.stdout


# ---------------------------------------------------------------------------
# /now/ — released changelog Highlights projection (spec/site-now-surface)
#
# Eligibility is structural: versioned + dated + not beneath `[Unreleased]`.
# Every fixture below is mutation-sensitive — each asserts a DIFFERENT payload
# for a one-token source change, so a parser that ignored placement or ordering
# could not pass them.
# ---------------------------------------------------------------------------

_RELEASED = """# Changelog

## [Unreleased]

### [pkg-a][9.9.9] — 2026-08-18

#### Highlights

- Unreleased highlight that must never publish.

## [pkg-b][1.0.0] — 2026-08-17

### Highlights

- Released highlight that must publish.

### Changed

- A technical note that must not publish.
"""


def _groups(text):
    return build_site.project_now_highlights(text)["groups"]


def _bullets(group):
    return [h["source"] for h in group["highlights"]]


def test_unreleased_highlights_never_project_even_when_dated():
    """A date beneath `[Unreleased]` does not make an entry released.

    The real changelog nests dated, version-shaped `###` entries inside its
    first `## [Unreleased]` region, so this is the live shape rather than a
    hypothetical one. Placement decides eligibility; a positional "everything
    after the first release heading" rule would publish all of them.
    """
    groups = _groups(_RELEASED)
    assert [g["packages"][0]["name"] for g in groups] == ["pkg-b"]
    assert _bullets(groups[0]) == ["Released highlight that must publish."]


def test_promoting_an_entry_out_of_unreleased_publishes_it():
    """The same bytes, one heading level up, publish — proving rule 2 is live."""
    promoted = _RELEASED.replace(
        "### [pkg-a][9.9.9] — 2026-08-18", "## [pkg-a][9.9.9] — 2026-08-18"
    ).replace("#### Highlights", "### Highlights")
    names = [g["packages"][0]["name"] for g in _groups(promoted)]
    assert names == ["pkg-a", "pkg-b"], names


def test_a_released_entry_without_highlights_is_absent_from_now():
    """Missing Highlights is valid and simply does not publish."""
    text = _RELEASED.replace(
        "### Highlights\n\n- Released highlight that must publish.\n\n", ""
    )
    assert _groups(text) == []


def test_only_the_highlights_subsection_publishes():
    """Sibling groups such as `Changed` stay in the technical changelog."""
    published = " ".join(_bullets(_groups(_RELEASED)[0]))
    assert "technical note" not in published


def test_highlights_are_read_at_the_level_relative_to_their_entry():
    """A `Highlights` heading is found relative to its entry, not at a fixed depth.

    Both entries below are released; they sit at different heading levels, so a
    parser hard-coding `###` would silently drop one release's copy.
    """
    text = """# Changelog

## [pkg-a][1.0.0] — 2026-08-02

### Highlights

- Deep entry highlight.

# [pkg-b][2.0.0] — 2026-08-01

## Highlights

- Shallow entry highlight.
"""
    got = {g["packages"][0]["name"]: _bullets(g) for g in _groups(text)}
    assert got == {
        "pkg-a": ["Deep entry highlight."],
        "pkg-b": ["Shallow entry highlight."],
    }, got


def test_groups_sort_by_release_date_descending():
    text = """# Changelog

## [old][1.0.0] — 2026-08-01

### Highlights

- Older.

## [new][2.0.0] — 2026-08-09

### Highlights

- Newer.
"""
    assert [g["date"] for g in _groups(text)] == ["2026-08-09", "2026-08-01"]


def test_equal_dates_preserve_source_order():
    """Ties keep source order — the contract's tiebreak, and a real case.

    `changelog.md` carries many same-day releases, so a sort that reversed ties
    would reorder most of the page.
    """
    text = """# Changelog

## [first][1.0.0] — 2026-08-05

### Highlights

- First in source.

## [second][1.0.0] — 2026-08-05

### Highlights

- Second in source.
"""
    assert [g["packages"][0]["name"] for g in _groups(text)] == ["first", "second"]


def test_one_entry_releasing_two_packages_keeps_both_identities():
    """`[core][2.7.4] and [architect][0.14.5] — …` is a real heading shape."""
    text = """# Changelog

## [core][2.7.4] and [architect][0.14.5] — 2026-08-17

### Highlights

- Joint release.
"""
    got = _groups(text)[0]["packages"]
    assert got == [
        {"name": "core", "version": "2.7.4"},
        {"name": "architect", "version": "0.14.5"},
    ], got


def test_a_release_heading_without_a_trailing_date_fails_generation():
    """Package identity but no trailing date is malformed, not "not a release".

    Treating it as an ordinary heading is worse than failing: its Highlights are
    either dropped without a word or attached to whichever entry happens to be
    open, publishing copy under a release that does not claim it. Verified
    against the real changelog — no heading there carries a version without a
    trailing date, so this can only fire on an authoring mistake.
    """
    for title in ("## [pkg][1.0.0]", "## [pkg][1.0.0] — 2026-08-17 (yanked)"):
        text = f"""# Changelog

{title}

### Highlights

- Would be misfiled.
"""
        try:
            build_site.project_now_highlights(text)
        except ValueError as exc:
            assert "trailing release date" in str(exc), str(exc)
        else:  # pragma: no cover - the raise below is the failure report
            raise AssertionError(f"{title!r} did not fail generation")


def test_an_impossible_date_fails_generation_loudly():
    """A malformed release date raises rather than silently dropping the entry.

    Dropping it would under-report the launch window while looking successful.
    """
    text = """# Changelog

## [pkg][1.0.0] — 2026-13-01

### Highlights

- Impossible month.
"""
    try:
        build_site.project_now_highlights(text)
    except ValueError as exc:
        assert "impossible date" in str(exc)
    else:  # pragma: no cover - the assertion below is the failure report
        raise AssertionError("a 13th month did not fail generation")


def test_a_decorated_unreleased_heading_still_opens_an_unreleased_region():
    """The Unreleased test must not be defeated by decoration.

    An exact-match anchor fails OPEN here: a decorated heading stops registering
    as Unreleased, its region is recorded as released, and every dated child
    beneath it publishes. The emitted vocabulary check cannot catch that — the
    leaked bullet need not contain the word "unreleased" anywhere. Each variant
    below leaked in-progress copy before this was fixed.
    """
    for title in (
        "## [Unreleased]",
        "## Unreleased",
        "## [Unreleased] — 2026-08-18",
        "## Unreleased (2.9.0)",
        "## [Unreleased] (agentbundle)",
        "## Unreleased:",
        # Decoration. Each of these leaked before the test stopped being anchored
        # to the start of the heading.
        "## (Unreleased)",
        "## **Unreleased**",
        "## _Unreleased_",
        "## 🚧 Unreleased",
        "## — Unreleased —",
        # And the forms where the word is not the leading token at all. A
        # leading-token rule misses these three.
        "## Next (unreleased)",
        "## The unreleased queue",
        "## Pending / unreleased",
        "## Work not yet released — unreleased",
    ):
        # The dated child carrying Highlights is the load-bearing part of this
        # fixture: a bare prose heading with nothing beneath it cannot leak, so a
        # fixture without the child passes even while the leak is wide open.
        text = f"""# Changelog

{title}

### [pkg][9.9.9] — 2026-08-18

#### Highlights

- In-progress content that must never publish.
"""
        assert _groups(text) == [], f"{title!r} leaked its Highlights"


def test_the_reference_link_unreleased_heading_opens_a_region_not_an_entry():
    """`## [Unreleased][unreleased]` is release-SHAPED and means the opposite.

    It is the Markdown reference-link form older Keep a Changelog templates ship,
    and `docs/product/changelog.md` still carries the matching
    `[Unreleased]: https://…compare/v1.0.0...HEAD` definition it pairs with — so
    this is an upstream-canonical spelling, not a contrived one.

    It regressed when release identity was moved ahead of the region test: the
    guard that used to catch it compared through the Unreleased pattern, which had
    just been broadened to a bare `unreleased`, and `re.match` against a string
    starting with `[` can never succeed. Both halves of that change were right on
    their own; the interaction was the defect.
    """
    for title in (
        "## [Unreleased][unreleased] — 2026-08-18",
        "## [Unreleased][HEAD] — 2026-08-18",
        "## [unreleased][main] — 2026-08-18",
        # The VERSION slot, not just the name. A version left as `unreleased`
        # while the number is still being cut published its Highlights and
        # rendered the public label "agentbundle unreleased".
        "## [agentbundle][unreleased] — 2026-08-18",
        "## [core][UNRELEASED] — 2026-08-18",
        # And the multi-package form, which this changelog actually uses. Scoping
        # the guard to a single pair skipped these entirely.
        "## [Unreleased][unreleased] and [core][2.7.4] — 2026-08-17",
        "## [core][2.7.4] and [architect][unreleased] — 2026-08-17",
    ):
        text = f"""# Changelog

{title}

### [pkg][9.9.9] — 2026-08-18

#### Highlights

- In-progress content that must never publish.
"""
        assert _groups(text) == [], f"{title!r} leaked its Highlights"

    # And the undated form must not hard-fail the build on the missing date.
    undated = """# Changelog

## [Unreleased][unreleased]

### [pkg][9.9.9] — 2026-08-18

#### Highlights

- In-progress content that must never publish.
"""
    assert _groups(undated) == []


def test_a_package_named_unreleased_something_still_releases():
    """Release identity is decided FIRST, so a pack name cannot suppress its entry."""
    text = """# Changelog

## [unreleased-tools][1.0.0] — 2026-08-05

### Highlights

- Should publish.
"""
    groups = _groups(text)
    assert [g["packages"][0]["name"] for g in groups] == ["unreleased-tools"]


def test_prose_headings_are_not_release_entries_and_do_not_fail_the_build():
    """Ordinary prose must not be mistaken for a RELEASE, and must not break the build.

    Deliberately NOT "and must not open an Unreleased region": a heading like
    `### Fixed an unreleased regression` now does open one, on purpose, because
    failing closed beats guessing. It is reported so the withholding is
    diagnosable. What must never happen is the build stopping on a sentence —
    Markdown reference links share the `[a][b]` shape a release heading uses, so
    an unanchored search read these as malformed releases and raised.

    These fixtures carry no dated child, so they prove only the no-raise half.
    The leak half is `test_a_decorated_unreleased_heading_still_opens_an_unreleased_region`,
    whose fixtures do carry one — a child-less fixture cannot leak, which is
    exactly how an earlier round's hole stayed green.
    """
    for title in (
        "## Thanks to [everyone][credits] who filed issues",
        "## Migrating from [v1][v1-docs] to [v2][v2-docs]",
        "### Fixed an unreleased regression",
        "## Notes on unreleased material",
    ):
        text = f"""# Changelog

{title}

- a bullet
"""
        assert build_site.project_now_highlights(text)["groups"] == [], title


def test_a_heading_mentioning_unreleased_outside_a_region_is_reported():
    """Surfaced as a diagnostic, because it is a real near-miss worth seeing."""
    text = """# Changelog

## Notes on unreleased material

### Highlights

- Ambiguous.
"""
    parsed = build_site.parse_changelog_releases(text)
    assert [t for _, t in parsed.diagnostics["unreleased_regions"]] == [
        "Notes on unreleased material"
    ]


def test_a_misplaced_highlights_block_is_reported_rather_than_dropped_in_silence():
    """A refusal that says nothing is indistinguishable from writing nothing."""
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Changed

#### Highlights

- Nested too deep to publish.
"""
    assert _groups(text) == []
    parsed = build_site.parse_changelog_releases(text)
    assert [
        (level, title) for _, level, title in parsed.diagnostics["misplaced_highlights"]
    ] == [(4, "Highlights")]


def test_a_release_entry_closes_at_the_next_heading_of_its_own_level():
    """A later sibling heading must not donate its Highlights to an earlier release.

    Before the entry scope was tracked, `current` survived every following
    non-release heading, so these bullets were appended to `[old][0.1.0]` and
    published under a release that does not claim them.
    """
    text = """# Changelog

## [old][0.1.0] — 2026-08-01

### Highlights

- Legitimately belongs to old 0.1.0.

## Notes for maintainers

### Highlights

- Belongs to no release at all.
"""
    groups = _groups(text)
    assert len(groups) == 1
    assert _bullets(groups[0]) == ["Legitimately belongs to old 0.1.0."]


def test_a_child_group_heading_does_not_close_its_own_release_entry():
    """`### Added` is deeper than its entry, so the entry stays open.

    The guard against the previous test must close a SIBLING, not a child.
    """
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Added

- technical note

### Highlights

- Still attaches to pkg 1.0.0.
"""
    groups = _groups(text)
    assert len(groups) == 1
    assert _bullets(groups[0]) == ["Still attaches to pkg 1.0.0."]


def test_a_highlights_heading_below_the_entrys_immediate_child_level_is_ignored():
    """Only the entry's immediate child may be its Highlights block."""
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Changed

#### Highlights

- Nested two levels down; belongs to `Changed`, not to the release.
"""
    assert _groups(text) == []


def test_a_nested_fence_does_not_close_its_outer_block():
    """A ``` inside a ````-fenced sample must not end the fence.

    This was the one fail-open that survived two review rounds. The inner ```
    closed the block, the sample's release heading became a real release, and the
    trailing markers restored parity so the unterminated-fence raise never
    fired — `fake copy` published as a public highlight.
    """
    text = """# Changelog

## [real][1.0.0] — 2026-08-05

### Highlights

- Real.

````markdown
```
## [fake][9.9.9] — 2026-08-06

### Highlights

- fake copy
```
````
"""
    groups = _groups(text)
    assert [g["packages"][0]["name"] for g in groups] == ["real"]
    assert _bullets(groups[0]) == ["Real."]


def test_a_marker_run_with_an_info_string_does_not_close_a_fence():
    """CommonMark's third closer rule: nothing but whitespace after the run.

    Without it ```` ```bash ```` closes a ```` ``` ```` block, the sample's
    release heading becomes a real entry, and the trailing marker restores parity
    so the unterminated-fence raise never fires.
    """
    text = """# Changelog

## [real][1.0.0] — 2026-08-05

### Highlights

- Real.

```markdown
```bash
## [fake][9.9.9] — 2026-08-06

### Highlights

- fake copy
```
"""
    assert [g["packages"][0]["name"] for g in _groups(text)] == ["real"]


def test_an_indented_fence_is_still_skipped():
    """A fence indented under a list item is ordinary Markdown.

    Tightening the opener to `^ {0,3}` while fixing the closer rule regressed
    these into published copy — sample lines and literal backticks reaching the
    public page. The opener stays LOOSE on indentation, which fails closed.
    """
    for indent, label in ((" " * 2, "two spaces"), (" " * 4, "four spaces"), ("\t", "a tab")):
        text = (
            "# Changelog\n\n## [pkg][1.0.0] — 2026-08-05\n\n### Highlights\n\n"
            "- Example config:\n\n"
            f"{indent}```toml\n{indent}not-a-highlight = true\n{indent}```\n"
        )
        assert _bullets(_groups(text)[0]) == ["Example config:"], label


def test_a_tilde_fence_is_not_closed_by_a_backtick_run():
    """A closing fence must use the SAME marker character."""
    text = """# Changelog

## [real][1.0.0] — 2026-08-05

### Highlights

- Real.

~~~markdown
```
## [fake][9.9.9] — 2026-08-06

### Highlights

- fake copy
```
~~~
"""
    assert [g["packages"][0]["name"] for g in _groups(text)] == ["real"]


def test_an_unterminated_code_fence_fails_instead_of_swallowing_the_file():
    """One stray fence would otherwise silently discard every later release.

    The drift gate cannot notice, because expected and committed values both
    come from this parser — it would agree with its own blind spot.
    """
    text = """# Changelog

## [a][1.0.0] — 2026-08-05

### Highlights

- First.

```bash
echo "fence never closed"

## [b][2.0.0] — 2026-08-06

### Highlights

- Would vanish.
"""
    try:
        build_site.project_now_highlights(text)
    except ValueError as exc:
        assert "unterminated code fence" in str(exc)
        assert "line 9" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("an unterminated fence did not fail generation")


def test_a_commented_out_release_entry_does_not_publish():
    """`changelog.md` ships a commented-out release template, so this is its real shape.

    Before comments were skipped, the entry below published its Highlights —
    trailing `-->` included — and consumed a slugger slot that `github-slugger`
    never sees, which shifts every later `-N` duplicate suffix and points source
    links at the wrong release.
    """
    text = """# Changelog

<!--
## [draft][9.9.9] — 2026-08-18

### Highlights

- Commented out; must never publish.
-->

## [real][1.0.0] — 2026-08-05

### Highlights

- Real.
"""
    groups = _groups(text)
    assert [g["packages"][0]["name"] for g in groups] == ["real"]
    assert _bullets(groups[0]) == ["Real."]


def test_a_commented_heading_consumes_no_duplicate_slug_slot():
    """Anchor suffixes must count only headings the renderer actually emits."""
    text = """# Changelog

<!--
## [core][2.3.0] — 2026-08-07
-->

## [core][2.3.0] — 2026-08-07

### Highlights

- The only real one.
"""
    releases = build_site.parse_changelog_releases(text).releases
    assert [r["anchor"] for r in releases] == ["core230--2026-08-07"]


def test_a_comment_inside_a_fenced_block_is_sample_text_not_a_comment():
    """Fenced code wins over comment syntax."""
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- Real.

```html
<!-- a sample comment that never closes
```

## [later][2.0.0] — 2026-08-06

### Highlights

- Must still publish.
"""
    assert [g["packages"][0]["name"] for g in _groups(text)] == ["later", "pkg"]


def test_a_comment_opener_in_a_fence_info_string_does_not_swallow_later_releases():
    """An opener's info string is sample text, not cross-line comment state."""
    text = """# Changelog

## [core][2.0.0] - 2026-01-02

### Highlights

- second release

```bash <!-- setup
echo hi
```

## [core][1.0.0] - 2026-01-01

### Highlights

- first release

<!-- template -->
"""
    releases = build_site.parse_changelog_releases(text).releases
    assert [(release["date"], release["highlights"]) for release in releases] == [
        ("2026-01-02", ["second release"]),
        ("2026-01-01", ["first release"]),
    ]


def test_a_comment_before_a_fence_marker_in_real_comment_state_stays_a_comment():
    """A fence marker inside a real comment cannot suppress that comment state."""
    text = """# Changelog

## [core][2.0.0] - 2026-01-02

### Highlights

- second release

<!-- ```bash

## [core][1.0.0] - 2026-01-01

### Highlights

- first release
"""
    try:
        build_site.parse_changelog_releases(text)
    except ValueError as exc:
        assert "unterminated HTML comment" in str(exc)
        assert "line 9" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("an unclosed comment did not name its opener")


def test_an_unclosed_fence_with_a_comment_in_its_info_string_names_the_fence():
    """Fence precedence must retain the original unterminated-fence diagnostic."""
    text = """# Changelog

## [core][2.0.0] - 2026-01-02

### Highlights

- second release

```bash <!-- setup
echo hi

## [core][1.0.0] - 2026-01-01

### Highlights

- first release

<!-- template
"""
    try:
        build_site.parse_changelog_releases(text)
    except ValueError as exc:
        assert "unterminated code fence" in str(exc)
        assert "line 9" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("an unclosed fence did not name its opener")


def test_a_backticked_comment_opener_does_not_swallow_later_releases():
    """A code-span mention must not open a comment or trigger the final raise.

    Without code-span precedence, this prose opened an unterminated HTML
    comment and generation failed instead of publishing the later release.
    """
    text = """# Changelog

## [first][1.0.0] — 2026-08-05

### Highlights

- First.

A note mentioning `<!--` in backticks.

## [later][2.0.0] — 2026-08-06

### Highlights

- Later.
"""
    assert [g["packages"][0]["name"] for g in _groups(text)] == ["later", "first"]


def test_backticked_comment_markers_on_separate_lines_are_both_inert():
    """Separate code-span mentions must not hide a release between them.

    A code-span-blind parser paired these mentions as an HTML comment and
    published only one of the three releases.
    """
    text = """# Changelog

## [first][1.0.0] — 2026-08-05

A note mentioning `<!--` in backticks.

## [middle][2.0.0] — 2026-08-06

A note mentioning `-->` in backticks.

## [last][3.0.0] — 2026-08-07
"""
    releases = build_site.parse_changelog_releases(text).releases
    assert [release["packages"][0]["name"] for release in releases] == [
        "first", "middle", "last",
    ]


def test_backticks_inside_a_real_comment_do_not_mask_its_closer():
    """Backticks are literal inside HTML comments, so `-->` still closes one.

    Applying the code-span mask while already inside a comment would leave this
    real comment unterminated and swallow both releases below it.
    """
    text = """# Changelog

<!--
Backticks are literal inside a comment, so this `-->` closes it.

## [first][1.0.0] — 2026-08-05

## [later][2.0.0] — 2026-08-06
"""
    releases = build_site.parse_changelog_releases(text).releases
    assert [release["packages"][0]["name"] for release in releases] == [
        "first", "later",
    ]


def test_a_backticked_comment_opener_inside_a_fence_remains_sample_text():
    """Fence handling must stay ahead of code-span-aware comment handling.

    The backtick here is deliberately UNMATCHED, so it forms no code span and
    the new mask cannot rescue this line. Only the fence can, which is what
    makes the assertion discriminating: hoisting comment handling ahead of the
    fence state machine turns this sample into a real unterminated comment and
    the later release vanishes.

    Written with a matched pair first, it was inert for two independent reasons
    and passed under both that hoist and the code-span-blind parser it was
    added to catch — a test that could not go red for the reason it named.
    """
    text = """# Changelog

```markdown
A sample mentions `<!-- without a closing backtick or closer.
```

## [real][1.0.0] — 2026-08-05
"""
    releases = build_site.parse_changelog_releases(text).releases
    assert [release["packages"][0]["name"] for release in releases] == ["real"]


def test_comment_mentions_respect_matching_backtick_run_lengths():
    """Only an equal-length backtick run closes an inline code span.

    Treating any nearby backtick as a delimiter would miss the double-backtick
    span and the single-backtick span nested inside a longer run.
    """
    text = """# Changelog

## [first][1.0.0] — 2026-08-05

A double-backtick span mentions ``<!--`` safely.

## [middle][2.0.0] — 2026-08-06

A longer span contains a single-backtick span: ``` `<!--` ```.

## [last][3.0.0] — 2026-08-07
"""
    releases = build_site.parse_changelog_releases(text).releases
    assert [release["packages"][0]["name"] for release in releases] == [
        "first", "middle", "last",
    ]


def test_a_backtick_in_one_comment_does_not_mask_the_next_comments_opener():
    """Two real comments on one line are both stripped, not just the first.

    A skipped comment's interior is never scanned, so it contributes no pairing
    delimiter. Pairing once over the whole line instead paired the lone backtick
    inside comment one with the backtick inside comment two; the bogus span
    covered comment two's opener, so it read as a mention and its body
    published. This bullet shipped an internal maintainer note to the public
    /now/ page.
    """
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- Ship it <!-- don`t publish --> <!-- TODO: internal `note` for us -->.
"""
    assert _bullets(_groups(text)[0]) == ["Ship it  ."]


def test_a_backtick_in_a_comment_does_not_steal_a_later_mentions_partner():
    """A comment interior must not supply a PAIRING delimiter either.

    The near-miss this pins is subtler than masking a later opener, and it
    survived the first repair: an unbalanced backtick inside a real comment
    paired with the backtick that should have OPENED the mention below, leaving
    that mention unpaired and therefore unmasked. Generation then raised
    "unterminated HTML comment" for a line containing no such thing, failing
    the whole site build rather than publishing wrongly.

    Only interleaving comment detection with pairing fixes this; filtering a
    whole-line span list cannot, because the partner is already consumed.
    """
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- <!-- reviewer: drop the ` here --> Write `<!--` to mention the opener.
"""
    assert _bullets(_groups(text)[0]) == [
        "Write `<!--` to mention the opener."
    ]


def test_a_code_span_that_swallows_a_comment_opener_is_reported():
    """The one leak CommonMark leaves open is reported, not shipped silently.

    An unbalanced backtick pairs into the following real comment, so that
    comment's opener sits inside a code span, is never stripped, and its body
    publishes as literal code. Rendering stays CommonMark-faithful — the old
    whole-line regex stripped it, which was not — but this pipeline errs toward
    withholding, so the case earns a diagnostic that fails the required suite.
    """
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- Fixed a `quote issue <!-- TODO: don`t publish this internal note -->
"""
    parsed = build_site.parse_changelog_releases(text)
    assert [line for line, _ in parsed.diagnostics["code_span_split_comments"]] == [7]


def test_an_ordinary_backticked_mention_is_not_reported_as_a_split_comment():
    """The diagnostic must not fire on the shape this whole change exists for.

    Both legitimate forms stay silent: a mention with no closer anywhere, and
    one that fully encloses its own `-->`. The changelog carries many of each,
    and a diagnostic that flagged them would be noise on every correct line —
    which is how a fail-closed check gets disabled.
    """
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- A note mentioning `<!--` in backticks.
- A fully enclosed `<!-- x -->` mention.
"""
    parsed = build_site.parse_changelog_releases(text)
    assert parsed.diagnostics["code_span_split_comments"] == []


def test_every_inline_comment_pair_on_a_line_is_stripped_not_just_the_first():
    """The deleted `_COMMENT_INLINE_RE.sub` was GLOBAL; that must not regress.

    A stripper handling only the first pair per line passes every other test
    here and still parses the real changelog identically, so nothing else
    pins this. Its real failure is the companion test below: the trailing
    unterminated opener goes unnoticed and later releases publish silently.
    """
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- Fixed <!-- t1 --> a bug <!-- TODO --> today <!-- t3 -->.
"""
    assert _bullets(_groups(text)[0]) == ["Fixed  a bug  today ."]


def test_an_opener_after_a_closed_pair_on_the_same_line_still_opens_a_comment():
    """`<!-- a --><!--` leaves a real comment open, and the parse must say so.

    This is what a first-pair-only stripper gets wrong in a way that matters:
    it would consume the pair, never see the trailing opener, and publish the
    release below instead of failing.
    """
    text = """# Changelog

<!-- a --><!--

## [b][2.0.0] — 2026-08-06

### Highlights

- Would vanish.
"""
    try:
        build_site.project_now_highlights(text)
    except ValueError as exc:
        assert "unterminated HTML comment" in str(exc)
        assert "line 3" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("a trailing opener after a closed pair was missed")


def test_the_code_span_scan_stays_linear_on_a_long_backtick_run():
    """The copied scan must not be "simplified" into the backtracking regex.

    Upstream pins its own copy at packs/core/tests/skills/work-loop/
    test_lint_spec_status.py; this one needs its own guard, because no changelog
    line would ever exercise it and either trap is a one-line edit away.

    TWO independent axes, because each catches a different regression and
    neither catches the other:

    1. One long run — the SCAN. Substituting ``(`+)(?:(?!\\1).)*?\\1`` here was
       measured at 74 s against 0.4 ms (the source docstring cites 106 s from
       its own measurement of the same trap).
    2. A few hundred distinct-length runs followed by a long tail of length-1
       runs — the PAIRING. Reverting `next_same` to upstream's probe loop, which
       rescans on every unmatched run, was measured at 8.8 s against 0.11 s.

    The generator for (2) is load-bearing and was got wrong once: with only
    strictly-increasing runs the line length grows quadratically in run count,
    so BOTH implementations come out effectively linear in input size and the
    probe loop passed at 0.19 s — a guard that could not fail on the axis it
    named. The lead-plus-tail shape is what separates them.

    The 5 s ceiling sits ~45x above the real cost so a loaded CI box cannot
    flake it, and still well below either regression.
    """
    import time

    scan_axis = "`" * 12_000
    pairing_axis = "x".join("`" * (n + 2) for n in range(600)) + "x" + "`x" * 240_000
    for line in (scan_axis, pairing_axis):
        started = time.monotonic()
        build_site._strip_changelog_comments(line + "<!--")
        elapsed = time.monotonic() - started
        assert elapsed < 5.0, (
            f"the code-span scan took {elapsed:.1f}s on a {len(line)}-char "
            "backtick input; the backtracking regex measured 74s on the scan "
            "axis and the probe-loop pairing 8.8s on this one — restore the "
            "linear scan and the precomputed pairing"
        )


def test_an_unterminated_html_comment_fails_instead_of_swallowing_the_file():
    text = """# Changelog

<!-- opened and never closed

## [b][2.0.0] — 2026-08-06

### Highlights

- Would vanish.
"""
    try:
        build_site.project_now_highlights(text)
    except ValueError as exc:
        assert "unterminated HTML comment" in str(exc)
        assert "line 3" in str(exc), str(exc)
    else:  # pragma: no cover
        raise AssertionError("an unterminated comment did not fail generation")


def test_an_impossible_calendar_day_fails_generation():
    """`2026-02-31` passes a 1..31 range and renders as "31 February 2026"."""
    text = """# Changelog

## [pkg][1.0.0] — 2026-02-31

### Highlights

- Feb 31st.
"""
    try:
        build_site.project_now_highlights(text)
    except ValueError as exc:
        assert "impossible date" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("2026-02-31 did not fail generation")


def test_headings_inside_a_fenced_block_are_not_release_entries():
    """`#` inside a shell sample is a comment, and `-` is not a bullet."""
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- Real highlight.

```bash
## [fake][9.9.9] — 2026-08-06
- not a highlight
```
"""
    groups = _groups(text)
    assert [g["packages"][0]["name"] for g in groups] == ["pkg"]
    assert _bullets(groups[0]) == ["Real highlight."]


def test_a_wrapped_bullet_keeps_its_continuation_text():
    """Changelog bullets wrap; truncating one would cut public copy mid-sentence."""
    text = """# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- A highlight whose sentence
  continues on the next line.
"""
    assert _bullets(_groups(text)[0]) == [
        "A highlight whose sentence continues on the next line."
    ]


def test_a_blank_line_ends_the_last_bullet_before_the_next_release_anchor():
    """The rendered changelog puts an anchor line, after a blank, before each release.

    That anchor is not bullet text; appending it put raw HTML into the last
    highlight and broke `tools/check-core-release.py` for every Core release.
    """
    text = """# Changelog

<a id="pkg200--2026-08-06-aaaa"></a>

## [pkg][2.0.0] — 2026-08-06

### Highlights

- The newer highlight.

<a id="pkg100--2026-08-05-bbbb"></a>

## [pkg][1.0.0] — 2026-08-05

### Highlights

- The older highlight,
  wrapped.

  A second paragraph of the same bullet.
"""
    groups = _groups(text)
    assert _bullets(groups[0]) == ["The newer highlight."]
    assert _bullets(groups[1]) == [
        "The older highlight, wrapped. A second paragraph of the same bullet."
    ]


@pytest.mark.parametrize(
    "after",
    [
        "Outside para.\n\n  indented after outside.\n",
        "Outside para\n  lazy indented.\n",
        " one-space para.\n",
        "```\nx\n```\n  more.\n",
    ],
)
def test_text_after_a_bullet_has_ended_stays_out_of_it(after: str):
    """Once a shallower line ends the item, later indented text is not the bullet's."""
    text = f"""# Changelog

## [pkg][1.0.0] — 2026-08-05

### Highlights

- A.

{after}"""
    assert _bullets(_groups(text)[0]) == ["A."]


def test_the_projection_payload_matches_a_frozen_expectation():
    """Pin the exact payload shape, not merely that a pure function is pure.

    Calling the projection twice in one process cannot fail unless module state
    mutates, so a today-based filter added to the projection would pass a
    same-process equality check. Freezing the expected payload is what actually
    fails: any clock, window, build stamp, or renamed field changes it.
    """
    assert build_site.project_now_highlights(_RELEASED) == {
        "schemaVersion": 1,
        "groups": [
            {
                "packages": [{"name": "pkg-b", "version": "1.0.0"}],
                "date": "2026-08-17",
                "heading": "[pkg-b][1.0.0] — 2026-08-17",
                "changelogAnchor": "pkg-b100--2026-08-17",
                "highlights": [
                    {
                        "source": "Released highlight that must publish.",
                        "segments": [
                            {
                                "type": "text",
                                "value": "Released highlight that must publish.",
                            }
                        ],
                    }
                ],
            }
        ],
    }


def test_markdown_emphasis_becomes_typed_segments_not_raw_html():
    """The renderer receives typed segments, never a Markdown or HTML string.

    Raw Markdown would print literal asterisks on a public page; a raw HTML
    string would give an authored changelog an injection seam into that page.
    """
    segs = build_site.highlight_segments("**Lead.** Body with `code`.")
    assert segs == [
        {"type": "strong", "value": "Lead."},
        {"type": "text", "value": " Body with "},
        {"type": "code", "value": "code"},
        {"type": "text", "value": "."},
    ], segs


def test_now_links_only_internal_guide_paths():
    """Allow guide routes while retaining external and traversal links as plain text."""
    assert build_site.highlight_segments("[Guide](../guides/core/how-to/start.md)") == [
        {"type": "guide", "value": "Guide", "href": "/docs/guides/core/how-to/start/"}
    ]
    for url in ("https://example.invalid", "../guides/core/../../escape.md"):
        source = f"[Guide]({url})"
        assert build_site.highlight_segments(source) == [{"type": "text", "value": source}]


def test_an_unsupported_inline_form_stays_literal_rather_than_vanishing():
    """Text on the page is never less than the source says."""
    segs = build_site.highlight_segments("Plain _em_ text")
    assert "".join(s["value"] for s in segs) == "Plain _em_ text"


# ── The launch-seed window (AUTHORING rule, not a render filter) ───────────

def test_the_launch_window_is_seven_calendar_days_and_inclusive_at_both_ends():
    """Launch day and launch-day-minus-six are in; minus-seven is out."""
    start, end = build_site.launch_window("2026-08-18")
    assert (start, end) == ("2026-08-12", "2026-08-18")
    assert start <= "2026-08-18" <= end          # launch day itself
    assert start <= "2026-08-12" <= end          # day minus six
    assert not (start <= "2026-08-11" <= end)    # day minus seven


def test_the_window_does_not_filter_the_projection():
    """A released highlight older than the window still publishes.

    The window governs which entries should have GAINED a Highlights block by
    launch, not what `/now/` may show afterwards. Filtering at render time would
    make the page change at midnight from unchanged source.
    """
    old = """# Changelog

## [pkg][1.0.0] — 2020-01-01

### Highlights

- An old but released highlight.
"""
    assert len(_groups(old)) == 1


# ---------------------------------------------------------------------------
# /now/ against the real repository tree
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parent.parent
_CHANGELOG = _REPO_ROOT / "docs" / "product" / "changelog.md"
# CANONICAL statement of this figure; cite it from elsewhere rather than
# restating it. Measured at 172 releases on 2026-08-27. A floor of 130 is about
# 76% of that, leaving headroom for ordinary churn while still catching a
# collapse. Deliberately NOT an exact pin: the count moved 171 -> 172 during
# this change from one unrelated merge, which is precisely how an exact floor
# breaks on the next release.
_MIN_REAL_CHANGELOG_RELEASES = 130
_EMITTED_CHANGELOG = _REPO_ROOT / "build" / "docs" / "changelog" / "index.html"

# The day `/now/` launched. A historical fact, deliberately pinned rather than
# computed: the seven-day rule selected which entries were seeded AT LAUNCH, and
# a rolling window would turn "a released entry may omit Highlights" — which the
# contract explicitly allows — into a CI failure every time one did.
_LAUNCH_DATE = "2026-08-18"


def test_the_generator_projects_the_real_changelog_into_a_valid_payload():
    """The generator runs clean against the real changelog, not only a fixture.

    This replaces a staleness gate that compared a COMMITTED copy of the
    projection against its source. That copy is no longer tracked: every build
    path regenerates it before the renderer reads it, so there is no second copy
    left to disagree with the changelog. What that gate uniquely covered, and
    this keeps, is that the projection survives the real corpus — a fixture
    cannot catch a heading shape that only the shipped changelog contains.
    """
    source = _CHANGELOG.read_text(encoding="utf-8")
    payload = build_site.project_now_highlights(source)
    assert payload["schemaVersion"] == 1

    # Correspondence, derived from the parser rather than from a stored copy of
    # the answer: every free-standing release carrying Highlights must project
    # exactly once, with exactly its highlights. A shape-only assertion would
    # pass while the projection silently dropped releases.
    expected = {
        release["anchor"]: (release["date"], tuple(release["highlights"]))
        for release in build_site.parse_changelog_releases(source).releases
        if release["highlights"] and not release["unreleased"]
    }
    assert expected, "the real changelog carries no projectable highlights"

    projected = {
        group["changelogAnchor"]: (
            group["date"],
            tuple(h["source"] for h in group["highlights"]),
        )
        for group in payload["groups"]
    }
    assert len(projected) == len(payload["groups"]), "duplicate anchor projected"
    assert set(projected) == set(expected), (
        "projection does not match the changelog: "
        f"missing={sorted(set(expected) - set(projected))}, "
        f"unexpected={sorted(set(projected) - set(expected))}"
    )
    # Content, not only membership: a mutation that swapped one release's
    # highlight text while preserving every count would pass a cardinality check.
    differing = sorted(a for a in expected if projected[a] != expected[a])
    assert not differing, f"projected date or highlight text differs at: {differing}"


def test_the_real_changelog_has_no_silently_withheld_highlights():
    """Turn two advisory diagnostics into a required-suite failure.

    Failing closed means a highlight can stop publishing without anything going
    red — the note lands in the `pages.yml` DEPLOY log, not on a PR check, so the
    author sees a missing paragraph on the page and no failure anywhere. Both of
    these are zero on the real changelog today, so pinning them is free and makes
    every future occurrence an actionable failure naming the heading and line.

    Deliberately NOT `withheld_unreleased`: highlights sitting under
    `[Unreleased]` are the normal pre-release state the changelog preamble tells
    authors to expect, and they publish when the entry is promoted at release
    time. Pinning that would fail the build for doing the documented thing.
    """
    rel = _CHANGELOG.relative_to(_REPO_ROOT).as_posix()
    parsed = build_site.parse_changelog_releases(
        _CHANGELOG.read_text(encoding="utf-8")
    )
    # The message is built from the diagnostics rather than left to pytest's
    # tuple repr: `[(813, 4, 'Highlights')] == []` surfaces the line number but
    # makes the reader guess which number is the line and which the level.
    misplaced = [
        f"{rel}:{lineno}: '{'#' * level} {title}' is not its release entry's "
        "immediate child, so its bullets do not publish — move it one level up"
        for lineno, level, title in parsed.diagnostics["misplaced_highlights"]
    ]
    assert not misplaced, "\n".join(misplaced)

    regions = [
        f"{rel}:{lineno}: heading {title!r} reads as Unreleased, so every entry "
        "beneath it is withheld from /now/ — reword it, or use the canonical "
        "'## [Unreleased]' if that is what you meant"
        for lineno, title in parsed.diagnostics["unreleased_regions"]
    ]
    assert not regions, "\n".join(regions)

    # Fails closed for the same reason as the two above: the leak is invisible
    # on the page, because what publishes is a maintainer note that reads as
    # ordinary copy. Zero on the changelog today, so pinning it is free.
    split = [
        f"{rel}:{lineno}: an unbalanced backtick pairs into the HTML comment on "
        f"this line, so the comment's body publishes as code instead of being "
        f"stripped — close the backtick, or move the comment to its own line: "
        f"{source!r}"
        for lineno, source in parsed.diagnostics["code_span_split_comments"]
    ]
    assert not split, "\n".join(split)


def test_the_real_changelog_parser_keeps_a_sane_release_population():
    """A parser state leak must not silently collapse the real release history."""
    parsed = build_site.parse_changelog_releases(
        _CHANGELOG.read_text(encoding="utf-8")
    )
    actual = len(parsed.releases)
    assert actual >= _MIN_REAL_CHANGELOG_RELEASES, (
        f"the real changelog parsed only {actual} releases, below the safety floor "
        f"of {_MIN_REAL_CHANGELOG_RELEASES}; parser state likely swallowed the "
        "remaining release history — inspect HTML-comment and fenced-code handling "
        "in tools/changelog.py::parse_changelog_releases"
    )


def _unseparated_sections(text: str) -> list[str]:
    """Every heading not surrounded by exactly one blank line.

    Deliberately NOT called "free-standing". RFC-0095 D3 defines that term as a
    heading-LEVEL property — a released entry is written at `##` rather than
    nested under `[Unreleased]` — and the ratchet in
    tests/roster/test_workspace_status_projection.py already guards it with that
    meaning. Separation is an adjacent, unratified property, so it gets its own
    name rather than silently widening a governed one.

    Heading positions come from `build_site.parse_changelog_releases`; the
    reason is on `ParsedChangelog.headings`, which owns it.
    """
    lines = text.splitlines()
    problems: list[str] = []
    for heading in build_site.parse_changelog_releases(text).headings:
        if heading.level < 2:
            continue
        index = heading.lineno - 1
        # Each side is guarded against its OWN boundary. Skipping the whole
        # heading when it starts the file would also skip the `after` check, so
        # a `##` on line 1 welded to line 2 would pass; a heading on the last
        # line would symmetrically be reported for a blank line that cannot
        # exist.
        if index > 0:
            before = 0
            cursor = index - 1
            while cursor >= 0 and lines[cursor].strip() == "":
                before += 1
                cursor -= 1
            if before != 1:
                problems.append(
                    f"{heading.lineno}: '## {heading.title}' has {before} blank "
                    "lines above it, not 1"
                )
        if index < len(lines) - 1:
            after = 0
            cursor = index + 1
            while cursor < len(lines) and lines[cursor].strip() == "":
                after += 1
                cursor += 1
            if after != 1:
                problems.append(
                    f"{heading.lineno}: '## {heading.title}' has {after} blank "
                    "lines below it, not 1"
                )
    return problems


def test_every_changelog_section_is_separated():
    """No `##` section may be welded to its neighbour or double-spaced from it.

    Scoped to `docs/product/changelog.md`, at every heading level. The package
    changelogs under `packages/*/CHANGELOG.md` are peer artifacts under
    `docs/product/README.md` and are deliberately not covered: their instances sit in
    already-published release sections, which `tools/test_guide_typed_asides.py`
    treats as immutable history.

    Why a `/now/` assertion cannot substitute:
    [the fragmentation spike](../docs/product/research/changelog-fragmentation-spike.md)
    owns that evidence — the projection parser is blank-line blind, so the
    payload and every release record are byte-identical whether these separators
    are right or wrong. Covers `[Unreleased]` openers as well as released
    sections.
    """
    problems = _unseparated_sections(_CHANGELOG.read_text(encoding="utf-8"))
    rel = _CHANGELOG.relative_to(_REPO_ROOT).as_posix()
    assert not problems, (
        "changelog sections need exactly one blank line above and below each "
        f"heading — see the maintenance header in {rel}:\n"
        + "\n".join(f"  {rel}:{p}" for p in problems)
    )


def test_the_separation_check_detects_both_defect_shapes():
    """Mutation proof for the gate above, in the two shapes that actually occur.

    Without this, the gate passes vacuously if `headings` ever comes back empty
    or the arithmetic inverts, and a green run would mean nothing.
    """
    clean = (
        "# Changelog\n\n"
        "## [Unreleased]\n\n"
        "### Added\n\n"
        "- thing\n\n"
        "## [core][1.0.0] — 2026-01-01\n\n"
        "### Added\n\n"
        "- other thing\n"
    )
    assert _unseparated_sections(clean) == []

    doubled = clean.replace(
        "- thing\n\n## [core][1.0.0]", "- thing\n\n\n## [core][1.0.0]"
    )
    assert any("2 blank lines above" in p for p in _unseparated_sections(doubled))

    welded = clean.replace("## [Unreleased]\n\n### Added", "## [Unreleased]\n### Added")
    assert any("0 blank lines below" in p for p in _unseparated_sections(welded))

    # A heading inside a fenced block is sample text, so moving it next to its
    # neighbour must NOT trip the gate — this is the false-positive half.
    fenced = clean + "\n```markdown\n## [sample][9.9.9] — 2026-01-01\n### Added\n```\n"
    assert _unseparated_sections(fenced) == []

    # Both file boundaries. A heading opening the file is still checked BELOW,
    # and a heading closing it is not reported for the blank line it cannot have.
    assert any(
        "0 blank lines below" in p
        for p in _unseparated_sections("## [core][1.0.0] — 2026-01-01\n### Added\n")
    )
    assert _unseparated_sections("# Changelog\n\n## [Unreleased]") == []


def test_no_projected_release_heading_lives_under_an_unreleased_region():
    """Check the page's provenance against the RAW source, not the parser again.

    Re-asserting the parser's own predicate over the parser's own output cannot
    fail for the reason that matters. This instead walks the raw file, tracking
    `## [Unreleased]` regions by heading level independently, and requires every
    projected heading to appear outside all of them.
    """
    import re

    text = _CHANGELOG.read_text(encoding="utf-8")
    payload = build_site.project_now_highlights(text)
    assert payload["groups"], "the real changelog projects no highlight at all"

    released_headings, unreleased_headings = set(), set()
    region_level = None
    for raw in text.splitlines():
        m = re.match(r"^(#{1,6})[ \t]+(.+?)[ \t]*$", raw)
        if m is None:
            continue
        level, title = len(m.group(1)), m.group(2).strip()
        if region_level is not None and level <= region_level:
            region_level = None
        if re.match(r"^\[?unreleased\]?(\W|$)", title, re.IGNORECASE):
            region_level = level
            continue
        (unreleased_headings if region_level is not None else released_headings).add(title)

    assert unreleased_headings, "fixture drift: no Unreleased region found in the source"
    for group in payload["groups"]:
        assert group["heading"] in released_headings, group["heading"]
        assert group["heading"] not in unreleased_headings, group["heading"]


def test_the_launch_seed_covers_exactly_the_released_entries_in_its_window():
    """AC5, recorded as measured fact rather than restated as a rule.

    On the launch date the seven-day window held exactly ONE released entry —
    the pack's former name at 0.9.7 (changelog history keeps it). Every other entry dated inside that window sits
    beneath `[Unreleased]` and is therefore ineligible however recent it looks.
    Both halves are asserted: the eligible entry was seeded, and the ineligible
    ones were not silently promoted to make the page look busier.
    """
    text = _CHANGELOG.read_text(encoding="utf-8")
    start, end = build_site.launch_window(_LAUNCH_DATE)
    releases = build_site.parse_changelog_releases(text).releases
    in_window = [r for r in releases if start <= r["date"] <= end]

    released = [r for r in in_window if not r["unreleased"]]
    assert [r["anchor"] for r in released] == [
        "governance" "-extras097--2026-08-16"
    ], [r["heading"] for r in released]
    assert all(r["highlights"] for r in released), "a seeded entry lost its Highlights"

    unreleased = [r for r in in_window if r["unreleased"]]
    assert unreleased, "fixture drift: the window should still hold Unreleased entries"
    groups = build_site.project_now_highlights(text)["groups"]
    projected = {g["changelogAnchor"] for g in groups}
    assert not projected & {r["anchor"] for r in unreleased}

    # AC5 says "all AND ONLY", and the "only" half is about the LAUNCH SEED, not
    # about everything `/now/` will ever show. Quantifying over `groups` would
    # make the first post-launch highlight fail a required gate, and would
    # contradict both `test_the_window_does_not_filter_the_projection` and the
    # spec clause saying the projection applies no date window. Scoped to the
    # seeded anchors instead: every entry seeded AT LAUNCH came from the window.
    seeded = {r["anchor"] for r in released}
    assert seeded <= projected, sorted(seeded - projected)
    for group in groups:
        if group["changelogAnchor"] in seeded:
            assert start <= group["date"] <= end, group["heading"]


def test_release_anchors_match_the_emitted_page_one_for_one_in_order():
    """Full-corpus, ORDER-SENSITIVE correspondence against every emitted heading.

    Three weaker forms were tried and each let a real defect through:

    - Membership ("every anchor exists somewhere on the page") passes when two
      identical headings swap their `-N` suffixes, because both ids exist either
      way.
    - Resolving each anchor to its heading TEXT cannot separate duplicates —
      duplicates are duplicates precisely because their text is identical.
    - Checking only the anchors that actually PROJECT shrinks the corpus from 122
      release headings to the one group `/now/` currently shows, whose base is
      unique. Deleting `_Slugger`'s duplicate handling outright passed every
      test in both suites under that form.

    So this compares the whole sequence, in document order, against the emitted
    page. `pages.yml` runs it after the docs build; `build-check.yml` has no site
    build, hence the skip.
    """
    import re

    if not _EMITTED_CHANGELOG.exists():
        import os

        import pytest

        # Keyed on a DEDICATED variable, not on `CI`. GitHub Actions sets `CI` in
        # every job, and this module also runs in `gate-main`, which has no site
        # build — so gating on `CI` failed that job for a legitimately absent
        # artifact. Only the `pages.yml` step that builds the site sets
        # `REQUIRE_EMITTED_CHANGELOG`, and there a missing artifact means the
        # wiring broke: a fully-skipped pytest selection exits 0, which would
        # report success for the only check holding the duplicate-slug counter
        # against reality.
        message = (
            "needs the combined build: python3 tools/build-site.py && "
            "npm run build --prefix web && npm run build --prefix docs-site"
        )
        if os.environ.get("REQUIRE_EMITTED_CHANGELOG"):
            raise AssertionError(
                f"emitted changelog absent where it is required — {message}"
            )
        pytest.skip(message)

    page = _EMITTED_CHANGELOG.read_text(encoding="utf-8")
    emitted: list[tuple[str, str]] = []
    for match in re.finditer(
        r"<h[1-6][^>]*\bid=\"([^\"]+)\"[^>]*>(.*?)</h[1-6]>", page, re.S
    ):
        anchor, inner = match.group(1), match.group(2)
        if anchor.startswith("starlight__"):
            continue
        text = re.sub(r"<[^>]+>", "", inner)
        text = (
            text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            .replace("&quot;", '"').replace("&#39;", "'")
        )
        emitted.append((anchor, " ".join(text.split())))

    releases = build_site.parse_changelog_releases(
        _CHANGELOG.read_text(encoding="utf-8")
    ).releases
    assert releases, "no release entries parsed from the real changelog"

    expected = [(r["anchor"], " ".join(r["heading"].split())) for r in releases]
    # Starlight appends an anchor-link affordance, so match on the heading text
    # the parser saw being a prefix of the emitted text.
    actual = [
        (anchor, text)
        for anchor, text in emitted
        if any(anchor == want for want, _ in expected)
        or any(text.startswith(want_text) and want_text for _, want_text in expected)
    ]
    got_anchors = [a for a, _ in actual]
    want_anchors = [a for a, _ in expected]
    assert got_anchors == want_anchors, (
        "release anchors diverge from the emitted page in id or order:\n"
        f"  first mismatch at {next((i for i, (g, w) in enumerate(zip(got_anchors, want_anchors, strict=False)) if g != w), 'length')}\n"
        f"  parser: {want_anchors[:6]}\n  emitted: {got_anchors[:6]}"
    )
    # And the duplicates specifically, since they are the only place the parser's
    # `-N` counter and github-slugger can disagree.
    suffixed = [a for a in want_anchors if a.endswith("-1")]
    assert suffixed, "fixture drift: the changelog should still repeat two headings"
    for anchor in suffixed:
        base = anchor[: -len("-1")]
        assert base in got_anchors, base
        assert got_anchors.index(base) < got_anchors.index(anchor)


def test_the_public_work_surface_is_gone_from_marketing_inputs():
    """`/work/` is removed from routes and the generated marketing input.

    Asserted over source rather than the build so it holds in the required suite,
    which runs without a site build.
    """
    forbidden = [
        _REPO_ROOT / "web" / "src" / "pages" / "work",
        _REPO_ROOT / "web" / "src" / "components" / "work",
        _REPO_ROOT / "web" / "src" / "lib" / "work-index.ts",
        _REPO_ROOT / "web" / "src" / "test" / "work-index.test.ts",
        _REPO_ROOT / "tools" / "export_work_index.py",
        _REPO_ROOT / "tools" / "test_export_work_index.py",
    ]
    present = [str(p.relative_to(_REPO_ROOT)) for p in forbidden if p.exists()]
    assert not present, f"retired work-index surface still present: {present}"

    # Derived from site.toml here rather than read from the generated file.
    # The docstring above says this asserts over source; reading the generated
    # copy only approximated that, and that copy is no longer tracked.
    projection = build_site.project_shared_chrome(_shared_chrome_fixture())["marketing"]
    destinations = [
        link
        for section in (
            projection["header"],
            *(group["destinations"] for group in projection["footer"]),
        )
        for link in section
    ]
    assert all(link["target"] != "/work/" for link in destinations)
    assert any(link["id"] == "now" and link["target"] == "/now/" for link in destinations)

    # The projection check above cannot see a hand-written literal reintroduced
    # into a component, and the emitted-output check that would runs only when a
    # build exists. Keep a source-level scan so the required suite still fails.
    layout = _REPO_ROOT / "web" / "src" / "components" / "layout"
    marketing_chrome = [layout / "SiteNav.astro", layout / "SiteFooter.astro"]
    with_work = [
        str(path.relative_to(_REPO_ROOT))
        for path in marketing_chrome
        if "/work/" in path.read_text(encoding="utf-8")
    ]
    assert not with_work, f"marketing chrome reintroduced a /work/ literal: {with_work}"


# Git blob hashes of the frozen m6 artifacts, recorded from `origin/main` at
# `0152c1da` before this spec shipped. AC11 promises they stay BYTE-unchanged, so
# the gate has to compare bytes: asserting the files exist and still say
# "Shipped" leaves every paragraph free to be rewritten.
_FROZEN_M6_BLOBS = {
    "docs/specs/m6-astro-work-index/spec.md": "7432ed7f5be1a744a2371c659bbe2456fc4f765b",
    "docs/specs/m6-astro-work-index/plan.md": "cc00d0b577120423d0e746a797a532462422cb26",
}


def test_the_frozen_work_index_spec_remains_byte_unchanged():
    """AC11: the shipped m6 spec and plan are historical provenance, not living docs.

    Compared by content hash rather than by "does it still exist and say
    Shipped", which cannot fail for a rewrite. Uses git's own blob-id function so
    the recorded values are reproducible with `git hash-object <path>`.
    """
    import hashlib

    for rel, expected in _FROZEN_M6_BLOBS.items():
        raw = (_REPO_ROOT / rel).read_bytes()
        # git blob id = sha1("blob <len>\0" + bytes). `usedforsecurity=False`
        # because this is content ADDRESSING, not a security control — the
        # algorithm is dictated by git's object format, not chosen here.
        actual = hashlib.sha1(
            b"blob " + str(len(raw)).encode() + b"\0" + raw,
            usedforsecurity=False,
        ).hexdigest()
        assert actual == expected, (
            f"{rel} is no longer byte-identical to its frozen record "
            f"(expected {expected}, got {actual}); AC11 forbids rewriting it"
        )

    # AC11's other half: the LIVING index is where supersession is recorded,
    # since the frozen artifacts may not be annotated. Nothing else asserts it,
    # so the pointer could be reverted silently.
    # The spec index was retired (ADR-0112), and the predecessor's own bytes are
    # pinned by this suite, so the pointer cannot live on its Status line either.
    # The successor records the relationship from its side, which is the surviving
    # source: this assertion reads there rather than at a retired second home.
    successor = (_REPO_ROOT / "docs" / "specs" / "site-now-surface" / "spec.md").read_text(
        encoding="utf-8"
    )
    assert "m6-astro-work-index" in successor, "successor no longer names its predecessor"


# ---------------------------------------------------------------------------
# The generated renderer inputs are NOT committed. What makes that safe is that
# every npm entry point projects them first, so a clean checkout can build or
# test without a prior step. Delete a hook and the failure is a confusing
# module-resolution error in CI, far from its cause — so the hooks are pinned.
# ---------------------------------------------------------------------------

_GENERATOR_HOOK = "python3 ../tools/build-site.py --renderer-inputs"
_REQUIRED_HOOKS = {
    "web": ("prebuild", "predev", "pretest", "preastro"),
    "docs-site": ("prebuild", "predev", "pretest:plugins", "preastro"),
}
# Per package, not global: these serve or exercise an already-built artifact and
# import no generated source. `test:e2e:gate` starts `npm run preview`
# (web/playwright.config.ts) and, by docs/guides/how-to/verify-a-site-release.md,
# requires both site builds first.
# `social` regenerates the Open Graph card from `web/src/styles/tokens.css`,
# which is a hand-maintained source, not a projected renderer input. A
# `presocial` hook would run the generator for an input the script never reads
# and would misstate the dependency. Exempt for the same reason as `preview`.
# `lint:css` is exempt on the same ground. Stylelint extracts the `<style>`
# blocks from `src/**/*.{css,astro}` through `postcss-html`; it never resolves
# a frontmatter `import`, and the projected inputs are `.json`, which its glob
# does not match. Verified by moving `web/src/lib/shared-chrome.generated.json`
# aside and re-running the script: identical output, same 11 token errors, no
# module-resolution error. A `prelint:css` hook would therefore project an
# input this script cannot read.
_HOOK_EXEMPT = {
    "web": {"preview", "test:e2e:gate", "social", "lint:css"},
    "docs-site": {"preview"},
}


def test_site_build_projects_once_then_suppresses_package_lifecycle_hooks():
    """The aggregate target owns projection before both package builds."""
    makefile = (_REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    lines = makefile.splitlines()
    target_index = lines.index(
        "site-build: site-sync  ## Build full site → build/ (marketing) + build/docs/ (Starlight)"
    )
    recipe: list[str] = []
    for line in lines[target_index + 1:]:
        if not line.startswith("\t"):
            break
        recipe.append(line.strip())

    assert recipe == [
        "npm run build --prefix web --ignore-scripts",
        "npm run build --prefix docs-site --ignore-scripts",
    ]


def test_every_npm_entry_point_projects_its_renderer_inputs_first():
    """Each runnable npm script that imports a generated input has a pre-hook.

    Both packages are checked in one pass and every problem is reported, so a
    missing hook in `web/` cannot hide one in `docs-site/`.
    """
    problems: list[str] = []

    for package, required in sorted(_REQUIRED_HOOKS.items()):
        scripts = json.loads(
            (_REPO_ROOT / package / "package.json").read_text(encoding="utf-8")
        )["scripts"]
        hooks = {f"pre{name}" for name in scripts}

        # Every non-exempt runnable script must have a pre-hook, and that hook
        # must be the generator — not merely some pre-hook. Only the hooks this
        # package actually declares are skipped, so an ordinary future script
        # whose name starts with "pre" is still checked.
        for name in sorted(scripts):
            if name in hooks or name in _HOOK_EXEMPT[package]:
                continue
            actual = scripts.get(f"pre{name}")
            if actual != _GENERATOR_HOOK:
                problems.append(
                    f"{package}/package.json: `pre{name}` must run "
                    f"`{_GENERATOR_HOOK}`; found {actual!r}"
                )

        # Named explicitly as well, so deleting a script and its hook together
        # cannot quietly shrink what this test covers.
        for hook in required:
            if scripts.get(hook) != _GENERATOR_HOOK:
                problems.append(
                    f"{package}/package.json: required hook `{hook}` must run "
                    f"`{_GENERATOR_HOOK}`; found {scripts.get(hook)!r}"
                )

    assert not problems, "\n".join(problems)


# ---------------------------------------------------------------------------
# Product changelog fragments — T7 of spec/product-changelog-fragments
# ---------------------------------------------------------------------------

_APPROVED_BASE_NOW_SHA = "72305605f91380cc591c488a956695f8d2856770411f514a7d12a8705d538b40"
_CURRENT_HEAD_NOW_SHA = "3eead7a920851bef972c9e0636a0e859e12353bee6ef21d04aef0f489a4fd614"


def _fragment_source(
    fragment_id: str,
    *,
    package_name: str = "core",
    version: str = "3.0.0",
    date: str = "2026-09-29",
    highlights: tuple[str, ...] = ("Fragment highlight.",),
) -> str:
    packages = [{"name": package_name, "version": version}]
    anchor = build_site._changelog._compose_fragment_anchor(packages, date, fragment_id)
    bullets = "\n".join(f"- {highlight}" for highlight in highlights)
    return (
        "+++\n"
        "schema = 1\n"
        f'id = "{fragment_id}"\n'
        f'anchor = "{anchor}"\n'
        f"date = {date}\n"
        "[[packages]]\n"
        f'name = "{package_name}"\n'
        f'version = "{version}"\n'
        "+++\n"
        "## Highlights\n"
        f"{bullets}\n"
    )


def _write_fragment(
    directory: Path,
    fragment_id: str,
    *,
    package_name: str = "core",
    version: str = "3.0.0",
    highlight: str = "Fragment highlight.",
) -> Path:
    path = directory / f"{fragment_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        _fragment_source(
            fragment_id,
            package_name=package_name,
            version=version,
            highlights=(highlight,),
        ),
        encoding="utf-8",
    )
    return path


def _baseline_for_fragments() -> str:
    return (
        "# Changelog\n\n"
        "## [core][3.0.0] — 2026-09-28\n\n"
        "### Highlights\n\n"
        "- Historical released version.\n"
    )


def _write_pack_metadata(root: Path, *, version: str) -> Path:
    pack = root / "packs/core"
    pack.mkdir(parents=True)
    (pack / "pack.toml").write_text(
        "[pack]\n"
        'name = "core"\n'
        f'version = "{version}"\n',
        encoding="utf-8",
    )
    site_toml = root / "site.toml"
    site_toml.write_text(
        "[[groups]]\n"
        'label = "Foundation"\n'
        'packs = ["core"]\n',
        encoding="utf-8",
    )
    return site_toml


def _payload_sources(payload: dict) -> set[str]:
    return {
        highlight["source"]
        for group in payload["groups"]
        for highlight in group["highlights"]
    }


def test_changelog_model_approved_base_zero_fragment_sha_matches_shipping_projector(
    tmp_path: Path,
):
    result = subprocess.run(
        ["git", "show", "93bf9cc9e:docs/product/changelog.md"],
        check=True,
        capture_output=True,
        text=True,
    )
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    baseline.parent.mkdir(parents=True)
    baseline.write_text(result.stdout, encoding="utf-8")
    shipping_payload = build_site.project_now_highlights(result.stdout)

    payload, _diagnostics = build_site.generate_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=tmp_path / "now-highlights.generated.json",
        changelog_out=tmp_path / "changelog.md",
        root=tmp_path,
    )

    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    assert payload == shipping_payload
    assert __import__("hashlib").sha256(rendered.encode("utf-8")).hexdigest() == (
        _APPROVED_BASE_NOW_SHA
    )


def test_changelog_model_current_head_zero_fragment_sha_is_preserved(tmp_path: Path):
    baseline = _REPO_ROOT / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    now_out = tmp_path / "now-highlights.generated.json"
    changelog_out = tmp_path / "changelog.md"

    payload, _diagnostics = build_site.generate_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=now_out,
        changelog_out=changelog_out,
    )

    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    assert __import__("hashlib").sha256(rendered.encode("utf-8")).hexdigest() == (
        _CURRENT_HEAD_NOW_SHA
    )
    assert payload["schemaVersion"] == 1


def test_changelog_model_releases_fragments_from_pack_metadata(tmp_path: Path):
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    baseline.parent.mkdir(parents=True)
    baseline.write_text("# Changelog\n", encoding="utf-8")
    site_toml = _write_pack_metadata(tmp_path, version="3.1.0")
    _write_fragment(
        fragments,
        "11111111-1111-4111-8111-111111111111",
        version="3.1.0",
        highlight="Current pack version ships.",
    )
    _write_fragment(
        fragments,
        "22222222-2222-4222-8222-222222222222",
        version="9.0.0",
        highlight="Future pack version stays pending.",
    )

    payload, _diagnostics = build_site.generate_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=tmp_path / "now.json",
        changelog_out=tmp_path / "changelog.md",
        root=tmp_path,
        site_toml=site_toml,
    )

    sources = _payload_sources(payload)
    assert "Current pack version ships." in sources
    assert "Future pack version stays pending." not in sources
    emitted = (tmp_path / "changelog.md").read_text(encoding="utf-8")
    assert "## [Unreleased]" in emitted
    assert "### [core][9.0.0] — 2026-09-29" in emitted


def test_changelog_model_keeps_older_fragment_released_after_pack_advances(
    tmp_path: Path,
):
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    baseline.parent.mkdir(parents=True)
    baseline.write_text("# Changelog\n", encoding="utf-8")
    site_toml = _write_pack_metadata(tmp_path, version="3.1.0")
    _write_fragment(
        fragments,
        "11111111-1111-4111-8111-111111111111",
        version="3.0.0",
        highlight="Older released fragment remains shipped.",
    )

    payload, _diagnostics = build_site.generate_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=tmp_path / "now.json",
        changelog_out=tmp_path / "changelog.md",
        root=tmp_path,
        site_toml=site_toml,
    )

    assert "Older released fragment remains shipped." in _payload_sources(payload)
    assert "## [Unreleased]" not in (tmp_path / "changelog.md").read_text(
        encoding="utf-8"
    )


def test_changelog_model_fails_closed_for_missing_and_uncomparable_versions(
    tmp_path: Path,
):
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    baseline.parent.mkdir(parents=True)
    baseline.write_text("# Changelog\n", encoding="utf-8")
    site_toml = _write_pack_metadata(tmp_path, version="3.1.0-rc")
    _write_fragment(
        fragments,
        "11111111-1111-4111-8111-111111111111",
        version="3.1.0-rc",
        highlight="Exact uncomparable manifest version may ship.",
    )
    _write_fragment(
        fragments,
        "22222222-2222-4222-8222-222222222222",
        version="3.1.1-rc",
        highlight="Different uncomparable version stays pending.",
    )
    _write_fragment(
        fragments,
        "33333333-3333-4333-8333-333333333333",
        package_name="missing-pack",
        version="1.0.0",
        highlight="Missing pack metadata stays pending.",
    )

    payload, _diagnostics = build_site.generate_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=tmp_path / "now.json",
        changelog_out=tmp_path / "changelog.md",
        root=tmp_path,
        site_toml=site_toml,
    )

    sources = _payload_sources(payload)
    assert "Exact uncomparable manifest version may ship." in sources
    assert "Different uncomparable version stays pending." not in sources
    assert "Missing pack metadata stays pending." not in sources


def test_changelog_model_payload_matches_unchanged_now_consumer_guards():
    guarded_consumers = (
        "web/src/pages/now/index.astro",
        "web/src/pages/now/page/[page].astro",
        "web/src/pages/now/archive/index.astro",
        "web/src/pages/now/[release].astro",
        "web/src/pages/now/feed.xml.ts",
    )
    for consumer in guarded_consumers:
        source = (_REPO_ROOT / consumer).read_text(encoding="utf-8")
        assert "now-highlights.generated.json" in source
        assert "projection.schemaVersion !== 1" in source

    component = (
        _REPO_ROOT / "web/src/components/now/NowHighlights.astro"
    ).read_text(encoding="utf-8")
    for field in (
        "readonly packages:",
        "readonly date: string;",
        "readonly heading: string;",
        "readonly changelogAnchor: string;",
        "readonly highlights:",
    ):
        assert field in component


def test_changelog_model_keeps_historical_anchors_and_fragment_anchors(tmp_path: Path):
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    now_out = tmp_path / "now-highlights.generated.json"
    changelog_out = tmp_path / "changelog.md"
    baseline.parent.mkdir(parents=True)
    baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
    first = _write_fragment(
        fragments,
        "11111111-1111-4111-8111-111111111111",
        highlight="First same-date fragment.",
    )
    second = _write_fragment(
        fragments,
        "22222222-2222-4222-8222-222222222222",
        highlight="Second same-date fragment.",
    )

    payload, _diagnostics = build_site.generate_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=now_out,
        changelog_out=changelog_out,
    )

    emitted = changelog_out.read_text(encoding="utf-8")
    historical = build_site.project_now_highlights(_baseline_for_fragments())
    historical_anchors = {group["changelogAnchor"] for group in historical["groups"]}
    payload_anchors = {group["changelogAnchor"] for group in payload["groups"]}
    first_anchor = build_site._changelog.validate_fragment(first).anchor
    second_anchor = build_site._changelog.validate_fragment(second).anchor
    assert historical_anchors <= payload_anchors
    assert first_anchor in payload_anchors
    assert second_anchor in payload_anchors
    assert f'id="{first_anchor}"' in emitted
    assert f'id="{second_anchor}"' in emitted
    first_group = [g for g in payload["groups"] if g["changelogAnchor"] == first_anchor]
    second_group = [g for g in payload["groups"] if g["changelogAnchor"] == second_anchor]
    assert len(first_group) == 1
    assert len(second_group) == 1
    assert first_group[0]["highlights"][0]["source"] == "First same-date fragment."
    assert second_group[0]["highlights"][0]["source"] == "Second same-date fragment."


def test_changelog_view_emits_starlight_frontmatter_without_duplicate_h1(
    tmp_path: Path,
):
    """The docs-site page is a Starlight entry, fragments present or not.

    Starlight's docsSchema() rejects an entry with no `title`, so a page written
    without frontmatter fails the whole docs-site build. The H1 assertion is the
    other half: the title is derived from `# Changelog`, and leaving that heading
    in the body renders the title twice.
    """
    for fragment_count in (0, 1):
        case = tmp_path / f"corpus-{fragment_count}"
        baseline = case / "docs/product/changelog.md"
        fragments = case / "docs/product/changelog.d"
        changelog_out = case / "changelog.md"
        baseline.parent.mkdir(parents=True)
        baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
        for index in range(fragment_count):
            _write_fragment(
                fragments, f"{index + 1:08d}-1111-4111-8111-111111111111"
            )

        build_site.generate_changelog_views(
            changelog=baseline,
            fragments=fragments,
            now_out=case / "now.json",
            changelog_out=changelog_out,
        )

        emitted = changelog_out.read_text(encoding="utf-8")
        assert emitted.startswith("---\n"), fragment_count
        frontmatter, _, body = emitted.partition("\n---\n")
        assert 'title: "Changelog"' in frontmatter, fragment_count
        assert "# Changelog" not in body, fragment_count


def test_changelog_view_matches_the_copy_file_frontmatter_path(tmp_path: Path):
    """One destination, one frontmatter treatment.

    The docs-site changelog used to be written through `copy_file`. This asserts
    the generator reproduces that path byte for byte, so the historical-output
    contract survives the move to a generated view.
    """
    baseline = tmp_path / "docs/product/changelog.md"
    changelog_out = tmp_path / "changelog.md"
    baseline.parent.mkdir(parents=True)
    baseline.write_text(_baseline_for_fragments(), encoding="utf-8")

    expected = build_site._rewrite_changelog(
        baseline.read_text(encoding="utf-8")
    )
    expected = build_site._inject_frontmatter(expected, baseline)

    build_site.generate_changelog_views(
        changelog=baseline,
        fragments=tmp_path / "docs/product/changelog.d",
        now_out=tmp_path / "now.json",
        changelog_out=changelog_out,
    )

    assert changelog_out.read_text(encoding="utf-8") == expected


def test_changelog_model_uses_one_historical_parse_for_views(tmp_path: Path, monkeypatch):
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    baseline.parent.mkdir(parents=True)
    baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
    _write_fragment(fragments, "11111111-1111-4111-8111-111111111111")
    calls = []
    original = build_site.parse_changelog_releases

    def counted(text: str):
        calls.append(text)
        return original(text)

    monkeypatch.setattr(build_site, "parse_changelog_releases", counted)

    build_site.generate_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=tmp_path / "now.json",
        changelog_out=tmp_path / "changelog.md",
    )

    assert len(calls) == 1


def test_changelog_model_reports_counts(tmp_path: Path, capsys):
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    baseline.parent.mkdir(parents=True)
    baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
    _write_fragment(fragments, "11111111-1111-4111-8111-111111111111")

    build_site.report_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=tmp_path / "now.json",
        changelog_out=tmp_path / "changelog.md",
    )

    out = capsys.readouterr().out
    assert "1 fragment(s)" in out
    assert "2 released highlight group(s)" in out
    assert "2 highlight(s)" in out


def test_changelog_model_fails_closed_without_replacing_views(tmp_path: Path):
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    now_out = tmp_path / "now.json"
    changelog_out = tmp_path / "changelog.md"
    baseline.parent.mkdir(parents=True)
    fragments.mkdir(parents=True)
    baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
    now_out.write_text("old now\n", encoding="utf-8")
    changelog_out.write_text("old changelog\n", encoding="utf-8")
    bad = fragments / "11111111-1111-4111-8111-111111111111.md"
    bad.mkdir()

    try:
        build_site.generate_changelog_views(
            changelog=baseline,
            fragments=fragments,
            now_out=now_out,
            changelog_out=changelog_out,
        )
    except build_site._changelog.FragmentValidationError:
        pass
    else:
        raise AssertionError("unsafe fragment directory was accepted")

    assert now_out.read_text(encoding="utf-8") == "old now\n"
    assert changelog_out.read_text(encoding="utf-8") == "old changelog\n"


def test_changelog_model_schema_refusal_keeps_existing_views(tmp_path: Path):
    baseline = tmp_path / "docs/product/changelog.md"
    fragments = tmp_path / "docs/product/changelog.d"
    now_out = tmp_path / "now.json"
    changelog_out = tmp_path / "changelog.md"
    baseline.parent.mkdir(parents=True)
    fragments.mkdir(parents=True)
    baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
    now_out.write_text("old now\n", encoding="utf-8")
    changelog_out.write_text("old changelog\n", encoding="utf-8")
    (fragments / "11111111-1111-4111-8111-111111111111.md").write_text(
        "+++\n"
        "schema = 2\n"
        'id = "11111111-1111-4111-8111-111111111111"\n'
        'anchor = "core-3-0-0-2026-09-29-11111111"\n'
        "date = 2026-09-29\n"
        "[[packages]]\n"
        'name = "core"\n'
        'version = "3.0.0"\n'
        "+++\n"
        "## Highlights\n"
        "- Invalid schema.\n",
        encoding="utf-8",
    )

    try:
        build_site.generate_changelog_views(
            changelog=baseline,
            fragments=fragments,
            now_out=now_out,
            changelog_out=changelog_out,
        )
    except build_site._changelog.FragmentValidationError:
        pass
    else:
        raise AssertionError("invalid fragment schema was accepted")

    assert now_out.read_text(encoding="utf-8") == "old now\n"
    assert changelog_out.read_text(encoding="utf-8") == "old changelog\n"


# ── AC-B8: no-substitute-seam fixture ────────────────────────────────────────

def test_generate_changelog_views_uses_collect_changelog_records(
    tmp_path: Path, monkeypatch,
) -> None:
    """AC-B8: generate_changelog_views must call collect_changelog_records, not a substitute."""
    import pytest as _pytest  # noqa: F401
    baseline = tmp_path / "changelog.md"
    baseline.write_text(
        "# Changelog\n\n## [core][1.0.0] — 2020-01-01\n\n### Highlights\n\n- Old.\n",
        encoding="utf-8",
    )
    fragments = tmp_path / "changelog.d"
    fragments.mkdir()
    now_out = tmp_path / "now.json"

    calls: list[str] = []
    original = build_site.collect_changelog_records

    def recording_collect(**kwargs):
        calls.append("collect_changelog_records")
        return original(**kwargs)

    monkeypatch.setattr(build_site, "collect_changelog_records", recording_collect)

    build_site.generate_changelog_views(
        changelog=baseline,
        fragments=fragments,
        now_out=now_out,
    )
    assert "collect_changelog_records" in calls, (
        "generate_changelog_views did not call collect_changelog_records"
    )


def test_build_site_threshold_constants_are_wired() -> None:
    """AC-B8: build-site.py exposes the threshold constants from changelog.py."""
    assert build_site._LOOSE_RELEASED_WARN == 375
    assert build_site._LOOSE_RELEASED_REFUSE == 500
    assert build_site._PENDING_WARN == 250


# ── K / AC-B8: threshold behavior — six fixtures through the real check path ──


def test_acb8_threshold_behavior(tmp_path: Path, monkeypatch) -> None:
    """K / AC-B8: six threshold fixtures via the real build-site comparison path.

    Thresholds are monkeypatched to small values (WARN=2, REFUSE=4, PENDING=3)
    so the fixtures need only 2–5 fragment files.  The real comparison code in
    generate_changelog_views runs unchanged.  Production constants are asserted
    at 375, 500 and 250 before patching.

    Mapping to the spec's six fixtures:
      released at WARN   (=375 analog) → passes cleanly    (2 > 2 is False)
      released at WARN+1 (=376 analog) → warns only        (3 > 2 True, 3 > 4 False)
      released at REFUSE (=500 analog) → warns, no refusal (4 > 2 True, 4 > 4 False)
      released REFUSE+1  (=501 analog) → refuses           (5 > 4 True)
      pending at PENDING (=250 analog) → passes cleanly    (3 > 3 is False)
      pending at PENDING+1(=251 analog)→ warns only        (4 > 3 True)
    """
    import warnings as _warnings

    # Assert production constants before patching.
    assert build_site._LOOSE_RELEASED_WARN == 375
    assert build_site._LOOSE_RELEASED_REFUSE == 500
    assert build_site._PENDING_WARN == 250

    SMALL_WARN = 2
    SMALL_REFUSE = 4
    SMALL_PENDING = 3

    monkeypatch.setattr(build_site, "_LOOSE_RELEASED_WARN", SMALL_WARN)
    monkeypatch.setattr(build_site, "_LOOSE_RELEASED_REFUSE", SMALL_REFUSE)
    monkeypatch.setattr(build_site, "_PENDING_WARN", SMALL_PENDING)

    def _run(label: str, n_released: int, n_pending: int):
        """Set up a fixture directory and call generate_changelog_views."""
        sub = tmp_path / label
        sub.mkdir()
        baseline = sub / "changelog.md"
        baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
        site_toml = _write_pack_metadata(sub, version="3.0.0")
        frags = sub / "changelog.d"
        frags.mkdir()
        now_out = sub / "now.json"
        # Released fragments carry core 3.0.0 (in inventory).
        for i in range(n_released):
            _write_fragment(frags, f"aa{i:06d}-0000-4000-8000-000000000001",
                            version="3.0.0")
        # Pending fragments carry core 4.0.0 (not in inventory).
        for i in range(n_pending):
            _write_fragment(frags, f"bb{i:06d}-0000-4000-8000-000000000002",
                            version="4.0.0")
        msgs: list[str] = []
        raised = None
        with _warnings.catch_warnings(record=True) as caught:
            _warnings.simplefilter("always")
            try:
                build_site.generate_changelog_views(
                    changelog=baseline, fragments=frags, now_out=now_out,
                    root=sub, site_toml=site_toml,
                )
            except build_site._changelog.FragmentValidationError as exc:
                raised = exc
        msgs = [str(w.message) for w in caught]
        return msgs, raised

    # --- released loose: at warn threshold (375 analog) → no warning, no refusal ---
    msgs, raised = _run("r-at-warn", n_released=SMALL_WARN, n_pending=0)
    assert not any("released" in m for m in msgs), (
        f"unexpected released warning at warn threshold: {msgs}"
    )
    assert raised is None, f"unexpected refusal at warn threshold: {raised}"

    # --- released loose: one above warn threshold (376 analog) → warns only ---
    msgs, raised = _run("r-above-warn", n_released=SMALL_WARN + 1, n_pending=0)
    assert any("released" in m for m in msgs), (
        f"no released warning above warn threshold: {msgs}"
    )
    assert raised is None, (
        f"unexpected refusal above warn threshold (warning only expected): {raised}"
    )

    # --- released loose: at refuse threshold (500 analog) → warns, no refusal ---
    msgs, raised = _run("r-at-refuse", n_released=SMALL_REFUSE, n_pending=0)
    assert any("released" in m for m in msgs), (
        f"no released warning at refuse threshold (should exceed warn): {msgs}"
    )
    assert raised is None, (
        f"unexpected refusal at (but not above) refuse threshold: {raised}"
    )

    # --- released loose: one above refuse threshold (501 analog) → refuses ---
    msgs, raised = _run("r-above-refuse", n_released=SMALL_REFUSE + 1, n_pending=0)
    assert raised is not None, (
        f"no refusal above refuse threshold; msgs: {msgs}"
    )

    # --- pending: at pending threshold (250 analog) → no warning ---
    msgs, raised = _run("p-at-pending", n_released=0, n_pending=SMALL_PENDING)
    assert not any("pending" in m.lower() for m in msgs), (
        f"unexpected pending warning at pending threshold: {msgs}"
    )
    assert raised is None, f"unexpected refusal at pending threshold: {raised}"

    # --- pending: one above pending threshold (251 analog) → warns only ---
    msgs, raised = _run("p-above-pending", n_released=0, n_pending=SMALL_PENDING + 1)
    assert any("pending" in m.lower() for m in msgs), (
        f"no pending warning above pending threshold: {msgs}"
    )
    assert raised is None, (
        f"unexpected refusal above pending warn threshold: {raised}"
    )


def _bundled_fixture(sub: Path, *, n_bundled: int, n_loose: int) -> tuple[Path, Path, Path]:
    """Build a fixture holding n_bundled records in parts and n_loose loose fragments."""
    sub.mkdir()
    baseline = sub / "changelog.md"
    baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
    site_toml = _write_pack_metadata(sub, version="3.0.0")
    frags = sub / "changelog.d"
    for i in range(n_bundled):
        _write_fragment(frags, f"cc{i:06d}-0000-4000-8000-000000000003", version="3.0.0")
    if n_bundled:
        build_site._changelog.compact_month(
            "2026-09", fragment_dir=frags, bundle_dir=sub / "changelog.months",
            released_versions={"core": {"3.0.0"}},
        )
    for i in range(n_loose):
        _write_fragment(frags, f"dd{i:06d}-0000-4000-8000-000000000004", version="3.0.0")
    return baseline, frags, site_toml


def test_build_reads_bundled_records_without_a_fragment_directory(tmp_path: Path) -> None:
    """D10 / AC-B8: a fully compacted checkout publishes every bundled record.

    Git keeps no empty directory, so after a full compaction `changelog.d/`
    is absent. The build must still read the parts, and its output must be
    byte-identical to the same records held as loose fragments.
    """
    outputs = {}
    for label, compact in (("loose", False), ("bundled", True)):
        sub = tmp_path / label
        sub.mkdir()
        baseline = sub / "changelog.md"
        baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
        site_toml = _write_pack_metadata(sub, version="3.0.0")
        frags = sub / "changelog.d"
        for i in range(3):
            _write_fragment(frags, f"ee{i:06d}-0000-4000-8000-000000000005", version="3.0.0")
        if compact:
            build_site._changelog.compact_month(
                "2026-09", fragment_dir=frags, bundle_dir=sub / "changelog.months",
                released_versions={"core": {"3.0.0"}},
            )
            frags.rmdir()  # what a fresh checkout of a fully compacted tree looks like
        now_out = sub / "now.json"
        changelog_out = sub / "complete.md"
        _payload, diagnostics = build_site.generate_changelog_views(
            changelog=baseline, fragments=frags, now_out=now_out,
            changelog_out=changelog_out, root=sub, site_toml=site_toml,
        )
        outputs[label] = (now_out.read_bytes(), changelog_out.read_bytes(), diagnostics)
    assert outputs["bundled"][2]["bundled_count"] == 3
    assert outputs["bundled"][2]["loose_count"] == 0
    assert outputs["bundled"][0] == outputs["loose"][0], "/now/ payload differs by storage form"
    assert outputs["bundled"][1] == outputs["loose"][1], "complete changelog differs by storage form"


def test_compact_and_build_classify_same_fragments_as_released(tmp_path: Path) -> None:
    """AC-B6 pinned: compact derives the same released-version inventory as the build.

    Both pathways (build-site's ``_released_versions_from_packs`` with
    ``discover_packs``, and changelog.py's ``released_versions_from_packs``
    with ``current_pack_versions``) must produce identical inventories for
    the same record set, pack manifests, and historical changelog.  That is
    what ensures compact moves exactly the fragments the build would classify
    as released (spec AC-B6).
    """
    sub = tmp_path / "repo"
    sub.mkdir()
    baseline = sub / "changelog.md"
    baseline.write_text(_baseline_for_fragments(), encoding="utf-8")
    # The pack's current version is absent from frozen history, so only the
    # pack-manifest read can classify the 3.1.0 fragment as released; an
    # ungrouped pack and an underscore pack exercise discovery parity.
    site_toml = _write_pack_metadata(sub, version="3.1.0")
    extra = sub / "packs" / "extra"
    extra.mkdir(parents=True)
    (extra / "pack.toml").write_text('[pack]\nname = "extra"\nversion = "1.2.0"\n', encoding="utf-8")
    hidden = sub / "packs" / "_template"
    hidden.mkdir(parents=True)
    (hidden / "pack.toml").write_text('[pack]\nname = "template"\nversion = "9.9.9"\n', encoding="utf-8")
    frags = sub / "changelog.d"
    _write_fragment(frags, "aa000001-0000-4000-8000-000000000001", version="3.1.0")
    _write_fragment(frags, "aa000002-0000-4000-8000-000000000002", version="3.2.0")

    # Both pathways read through the one reader for records.
    loose_recs, bundled_recs = build_site._changelog.collect_changelog_records(
        fragment_dir=frags,
        bundle_dir=sub / "changelog.months",
        retraction_path=sub / "changelog-retractions.toml",
    )
    all_records = loose_recs + bundled_recs
    parsed = build_site.parse_changelog_releases(baseline.read_text(encoding="utf-8"))

    # Build-site pathway: _released_versions_from_packs uses discover_packs.
    build_inventory = build_site._released_versions_from_packs(
        root=sub,
        site_toml=site_toml,
        fragments=all_records,
        historical=build_site._released_versions_from_parsed(parsed),
    )

    # Compact pathway: the exact inventory function the compact CLI passes to
    # compact_month, which resolves paths against the working directory.
    changelog_module = build_site._changelog
    inventory_fn = changelog_module.compact_inventory_fn(
        changelog_module.released_versions_from_parsed(parsed)
    )
    with contextlib.chdir(sub):
        compact_inventory = inventory_fn(all_records)

    assert "3.1.0" in build_inventory["core"]
    assert "3.2.0" not in build_inventory["core"]
    assert build_inventory == compact_inventory, (
        f"build and compact inventories differ:\n"
        f"  build:   {build_inventory}\n"
        f"  compact: {compact_inventory}"
    )


def test_compact_and_build_inventories_agree_on_the_real_repository() -> None:
    """AC-B6 pinned on real data: the compact CLI's inventory equals the build's.

    Runs both pathways against this repository's own pack manifests, frozen
    changelog and records, so a divergence between ``current_pack_versions``
    and ``discover_packs`` on any real pack fails here.
    """
    changelog_module = build_site._changelog
    product = _REPO_ROOT / "docs" / "product"
    loose_recs, bundled_recs = changelog_module.collect_changelog_records(
        fragment_dir=product / "changelog.d"
    )
    all_records = loose_recs + bundled_recs
    parsed = build_site.parse_changelog_releases(
        (product / "changelog.md").read_text(encoding="utf-8")
    )
    historical = changelog_module.released_versions_from_parsed(parsed)
    build_inventory = build_site._released_versions_from_packs(
        root=_REPO_ROOT,
        site_toml=_REPO_ROOT / "site.toml",
        fragments=all_records,
        historical=historical,
    )
    with contextlib.chdir(_REPO_ROOT):
        compact_inventory = changelog_module.compact_inventory_fn(historical)(all_records)
    assert build_inventory, "the real repository yields an empty inventory"
    assert build_inventory == compact_inventory


def test_build_ceiling_counts_loose_fragments_only(tmp_path: Path, monkeypatch) -> None:
    """AC-B8: bundled records never count toward the loose-fragment ceiling."""
    import warnings as _warnings

    monkeypatch.setattr(build_site, "_LOOSE_RELEASED_WARN", 1)
    monkeypatch.setattr(build_site, "_LOOSE_RELEASED_REFUSE", 2)
    baseline, frags, site_toml = _bundled_fixture(tmp_path / "mixed", n_bundled=3, n_loose=1)
    with _warnings.catch_warnings(record=True) as caught:
        _warnings.simplefilter("always")
        _payload, diagnostics = build_site.generate_changelog_views(
            changelog=baseline, fragments=frags, now_out=tmp_path / "now.json",
            root=tmp_path / "mixed", site_toml=site_toml,
        )
    assert diagnostics["bundled_count"] == 3 and diagnostics["loose_count"] == 1
    assert not any("released loose" in str(w.message) for w in caught), (
        "bundled records were counted toward the loose-fragment ceiling"
    )
