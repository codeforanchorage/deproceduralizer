"""Validation and normalization of statute review results."""
import pytest

from scripts.statute_review.apply_reviews import (
    is_ak_licensing_fee, normalize, severity_change, validate,
)
from scripts.statute_review.export_findings import authority_statutes, shorten, MAX_TEXT_CHARS


def result(**overrides):
    base = {"analysis_id": 1, "classification": "burdensome", "confidence": 0.8, "final_severity": 4,
            "reasoning": "The board chose this.", "statute_mandate": "authorized",
            "statutes_checked": ["AS 08.01.065"], "state_has_discretion": True}
    base.update(overrides)
    return base


FEE = {"issue_type": "fee_no_waiver", "citation": "12 AAC 02.145", "tier2_severity": 8}


class TestValidate:
    def test_good_result(self):
        assert validate(result()) is None

    @pytest.mark.parametrize("overrides", [
        {"classification": "harmful"}, {"final_severity": 11}, {"final_severity": "4"},
        {"statute_mandate": "maybe"}, {"confidence": 1.5}, {"confidence": None}, {"reasoning": "  "},
    ])
    def test_bad_result(self, overrides):
        assert validate(result(**overrides)) is not None

    def test_unrelated_may_have_no_severity(self):
        assert validate(result(classification="unrelated", final_severity=None)) is None


class TestAlaskaLicensingFeeRule:
    def test_title_12_fee_becomes_justified(self):
        out = normalize(FEE, result(), "ak")
        assert (out["classification"], out["statute_mandate"], out["state_has_discretion"]) == ("justified", "required", True)
        assert out["reviewer_classification"] == "burdensome"
        assert "AS 08.01.065" in out["reasoning"] and out["normalized_rule"]

    @pytest.mark.parametrize("finding, overrides", [
        ({**FEE, "citation": "12 AAC 28.850"}, {}),                      # not the central fee chapter
        ({**FEE, "issue_type": "notarization"}, {}),                     # not a fee finding
        (FEE, {"statutes_checked": ["AS 08.11.010"]}),                   # reviewer never read the statute
        (FEE, {"reasoning": "The fingerprint fee is set by AS 08.11.010."}),
        (FEE, {"reasoning": "Back fees for every lapsed period are not required."}),
        (FEE, {"classification": "unrelated", "final_severity": None}),
    ])
    def test_rule_does_not_apply(self, finding, overrides):
        assert not is_ak_licensing_fee(finding, result(**overrides))
        assert normalize(finding, result(**overrides), "ak")["classification"] == result(**overrides)["classification"]

    def test_rule_is_alaska_only(self):
        assert normalize(FEE, result(), "ny")["classification"] == "burdensome"


class TestNormalize:
    def test_unrelated_drops_severity(self):
        assert normalize(FEE, result(classification="unrelated", final_severity=3), "ak")["final_severity"] is None

    def test_missing_optional_fields_get_defaults(self):
        raw = result()
        del raw["state_has_discretion"]
        out = normalize({**FEE, "issue_type": "notarization"}, raw, "ak")
        assert out["factual_errors"] == [] and out["state_has_discretion"] is True
        assert out["federal_mandate_found"] is False

    def test_severity_change(self):
        assert severity_change(FEE, result(final_severity=3)) == -5
        assert severity_change(FEE, result(final_severity=None)) is None


class TestExport:
    def test_authority_statutes(self):
        content = "(a) Text citing AS 11.11.111.\n\nNotes\nEff. 1/1/2000, Register 152\nAuthority: AS 08.01.065 AS 08.63.050"
        assert authority_statutes(content) == ["AS 08.01.065", "AS 08.63.050"]
        assert authority_statutes("(a) No notes here.") == []

    def test_shorten_keeps_both_ends(self):
        text = "START" + "x" * (MAX_TEXT_CHARS * 2) + "END"
        short = shorten(text)
        assert short.startswith("START") and short.endswith("END") and len(short) < len(text)
        assert shorten("short") == "short"
