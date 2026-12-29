import pytest

from app.services.deps_dev_client import is_copyleft
from app.services.manifest_parser import PkgRef
from app.services.osv_fetcher import OSV_ECOSYSTEM, classify, fixed_in
from app.services.queries import version_key
from app.services.upgrade import first_fix

V3_CRIT = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"


def test_classify_cvss_vector():
    assert classify({"severity": [{"type": "CVSS_V3", "score": V3_CRIT}]}) == ("CRITICAL", 9.8)


def test_classify_fallback_and_unknown():
    assert classify({"database_specific": {"severity": "MODERATE"}}) == ("MEDIUM", None)
    assert classify({"severity": [{"type": "CVSS_V3", "score": "garbage"}]}) == (None, None)


def test_fixed_in_picks_lowest_fix_above_version():
    osv = {
        "affected": [
            {
                "package": {"name": "Django", "ecosystem": "PyPI"},
                "ranges": [
                    {"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "3.2.10"}]},
                    {"type": "ECOSYSTEM", "events": [{"introduced": "4.0"}, {"fixed": "4.0.2"}]},
                ],
            }
        ]
    }
    ref = PkgRef(1, "pypi", "django", "3.2.1")
    assert fixed_in(osv, ref) == "3.2.10"
    assert fixed_in(osv, PkgRef(1, "pypi", "django", "9.0")) is None
    assert fixed_in(osv, PkgRef(1, "pypi", "other", "3.2.1")) is None


def test_is_copyleft():
    assert is_copyleft("GPL-3.0-only")
    assert not is_copyleft("MIT")
    assert not is_copyleft("MIT OR GPL-2.0")
    assert is_copyleft("MIT AND GPL-2.0")


def test_fixed_in_ignores_git_ranges_and_bad_versions():
    ref = PkgRef(1, "pypi", "django", "3.2.1")

    def osv(*ranges):
        return {
            "affected": [
                {"package": {"name": "django", "ecosystem": "PyPI"}, "ranges": list(ranges)}
            ]
        }

    git = {"type": "GIT", "events": [{"fixed": "deadbeefcafe"}, {"fixed": "9.9"}]}
    junk = {"type": "ECOSYSTEM", "events": [{"fixed": "not-a-version!"}, {"fixed": "3.2.9"}]}
    assert fixed_in(osv(git), ref) is None  # never an arbitrary fixes[0]
    assert fixed_in(osv(git, junk), ref) == "3.2.9"  # bad entry skipped individually
    assert fixed_in(osv(junk), PkgRef(1, "pypi", "django", "weird!")) is None


@pytest.mark.parametrize(
    ("eco", "current", "fixes", "want"),
    [
        ("go", "v0.0.0-20190308221718-c2843e01d9a2", ["0.0.0-20200622213623-75b288015ac9"],
         "0.0.0-20200622213623-75b288015ac9"),
        ("npm", "1.2.3", ["1.2.3-0"], None),  # a prerelease of the current version, not a post
        ("npm", "1.2.3-0", ["1.2.3"], "1.2.3"),
        ("npm", "4.0.0-next.2", ["4.0.0-next.10", "4.0.0-next.3"], "4.0.0-next.3"),
        ("cargo", "1.0.0-alpha", ["1.0.0-alpha.1"], "1.0.0-alpha.1"),
        ("pypi", "1.0.0", ["1.0.0.post1"], "1.0.0.post1"),
    ],
)  # fmt: skip
def test_fixed_in_orders_versions_by_ecosystem(eco, current, fixes, want):
    events = [{"fixed": f} for f in fixes]
    package = {"name": "x", "ecosystem": OSV_ECOSYSTEM[eco]}
    osv = {"affected": [{"package": package, "ranges": [{"type": "SEMVER", "events": events}]}]}
    assert fixed_in(osv, PkgRef(1, eco, "x", current)) == want
    rows = [{"fixed_in": f, "ecosystem": eco} for f in fixes]
    assert first_fix(rows) == max(fixes, key=lambda f: version_key(f, eco))
