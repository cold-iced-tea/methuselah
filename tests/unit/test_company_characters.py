"""Automated checks for data/makers/company-characters.json and docs/companies/*.md."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CHARACTERS_JSON = REPO_ROOT / "data" / "makers" / "company-characters.json"
EARTH_START_JSON = REPO_ROOT / "data" / "makers" / "earth-start.json"
DOCS_DIR = REPO_ROOT / "docs" / "companies"

YEAR_RE = re.compile(r"\b(1[89]\d{2}|2[0-9]{3})\b")
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")
FORBIDDEN_BRIEF_TOKENS_ANY = re.compile(
    r"\b(Kash|Quiet Week|Recount|USNA|Ceres|Vesta|pre-Walkout|post-2030)\b|docs/",
    re.IGNORECASE,
)
PUBLIC_FIELDS = (
    "origins_summary",
    "proud_of",
    "bad_at",
    "worker_treatment",
    "hates_to_do",
    "how_it_decides",
    "rivals",
    "hardware_look",
    "mechanic_quotes",
    "historical_sources",
)


def _normalize_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _word_ngrams(text: str, n: int = 6) -> set[tuple[str, ...]]:
    words = _normalize_words(text)
    if len(words) < n:
        return set()
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


class TestCompanyCharacters(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = json.loads(CHARACTERS_JSON.read_text(encoding="utf-8"))
        cls.earth_start = json.loads(EARTH_START_JSON.read_text(encoding="utf-8"))
        cls.companies = cls.data["companies"]

    def test_schema_and_visibility_tiers(self) -> None:
        self.assertEqual(self.data["company_count"], len(self.companies))
        self.assertEqual(len(self.companies), 28)
        slugs = [c["slug"] for c in self.companies]
        self.assertEqual(len(slugs), len(set(slugs)))

        for c in self.companies:
            slug = c["slug"]
            yr = c["valid_for_year"]
            self.assertEqual(c["private_brief"]["valid_for_year"], yr, slug)
            self.assertEqual(c["private_brief"]["visibility"], "owner_agent_only", slug)
            self.assertEqual(
                c["later_history"]["visibility"],
                "history_engine_only_never_send_to_player",
                slug,
            )
            self.assertNotIn("hard_rules", c["private_brief"], slug)
            lines = c["private_brief"]["lines_it_hates_to_cross"]
            self.assertTrue(lines, f"{slug}: missing lines_it_hates_to_cross")
            for item in lines:
                self.assertTrue(item.get("line"), slug)
                self.assertTrue(item.get("cost_if_crossed"), slug)
                self.assertTrue(item.get("pressure_that_could_break_it"), slug)
            self.assertTrue(c["private_brief"].get("physical_or_legal_limits"), slug)
            for rival_slug in c["rival_slugs"]:
                self.assertIn(rival_slug, slugs, f"{slug} -> {rival_slug}")

        # East Gate starts at its 2060 founding, not 2030.
        by_slug = {c["slug"]: c for c in self.companies}
        self.assertEqual(by_slug["east-gate"]["valid_for_year"], 2060)

    def test_no_future_years_or_anachronisms_in_private_briefs(self) -> None:
        failures: list[str] = []
        for c in self.companies:
            slug = c["slug"]
            yr = c["valid_for_year"]
            blob = json.dumps(c["private_brief"], ensure_ascii=False)
            for m in YEAR_RE.finditer(blob):
                mentioned = int(m.group(1))
                if mentioned > yr:
                    ctx = blob[max(0, m.start() - 25) : m.end() + 25]
                    failures.append(f"{slug} (valid {yr}): future year {mentioned} in {ctx!r}")
            for m in FORBIDDEN_BRIEF_TOKENS_ANY.finditer(blob):
                failures.append(f"{slug} (valid {yr}): forbidden token {m.group(0)!r}")
            if yr < 2060 and re.search(r"\bWalkout\b", blob):
                failures.append(f"{slug} (valid {yr}): mentions capitalized future event 'Walkout'")
        self.assertEqual(failures, [], "\n".join(failures))

    def test_no_do_not_share_leaks_into_public_fields(self) -> None:
        failures: list[str] = []
        for c in self.companies:
            slug = c["slug"]
            pub_text = json.dumps({k: c[k] for k in PUBLIC_FIELDS}, ensure_ascii=False)
            pub_lower = pub_text.lower()
            pub_ngrams = _word_ngrams(pub_text, n=6)
            for secret in c["private_brief"]["do_not_share"]:
                detail = secret["detail"].strip()
                label = secret["label"].strip()
                if detail.lower() in pub_lower:
                    failures.append(f"{slug}: secret detail leaked verbatim: {label!r}")
                if len(label) >= 12 and label.lower() in pub_lower:
                    failures.append(f"{slug}: secret label leaked verbatim: {label!r}")
                overlap = _word_ngrams(detail, n=6) & pub_ngrams
                if overlap:
                    sample = " ".join(next(iter(overlap)))
                    failures.append(f"{slug}: secret 6-word overlap with public fields ({label!r}): {sample!r}")
        self.assertEqual(failures, [], "\n".join(failures))

    def test_all_company_doc_links_are_relative_and_resolve(self) -> None:
        md_files = sorted(DOCS_DIR.glob("*.md"))
        self.assertEqual(len(md_files), 30)  # 28 firms + README + stress-test-bad-year
        failures: list[str] = []
        for md in md_files:
            text = md.read_text(encoding="utf-8")
            if "file://" in text:
                failures.append(f"{md.name}: contains file:// URL")
            if "/home/" in text or "/Users/" in text:
                failures.append(f"{md.name}: contains absolute home path")
            for m in LINK_RE.finditer(text):
                target = m.group(1).strip()
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                if target.startswith("/"):
                    failures.append(f"{md.name}: absolute link {target!r}")
                    continue
                resolved = (md.parent / target).resolve()
                if not resolved.exists():
                    failures.append(f"{md.name}: broken relative link {target!r} -> {resolved}")
        self.assertEqual(failures, [], "\n".join(failures))

    def test_no_future_canon_in_public_fields(self) -> None:
        failures: list[str] = []
        pub_keys = (
            "origins_summary",
            "proud_of",
            "bad_at",
            "worker_treatment",
            "hates_to_do",
            "how_it_decides",
            "rivals",
            "hardware_look",
            "mechanic_quotes",
        )
        for c in self.companies:
            slug = c["slug"]
            yr = c["valid_for_year"]
            blob = json.dumps({k: c[k] for k in pub_keys}, ensure_ascii=False)
            for m in FORBIDDEN_BRIEF_TOKENS_ANY.finditer(blob):
                failures.append(f"{slug} (valid {yr}): public forbidden token {m.group(0)!r}")
            for m in re.finditer(r"\b(20[789]\d|21\d{2}|22\d{2})\b", blob):
                failures.append(f"{slug} (valid {yr}): public future year {m.group(1)}")
            if yr < 2060 and re.search(r"\bWalkout\b", blob):
                failures.append(f"{slug} (valid {yr}): public mention of future event 'Walkout'")
        self.assertEqual(failures, [], "\n".join(failures))

    def test_earth_start_anchors_match_source(self) -> None:
        countries = self.earth_start["labour_power_demographics"]["countries"]
        us_elec = self.earth_start["labour_power_demographics"]["us_state_industrial_electricity_cents_kwh_2026"]
        margins = self.earth_start["companies"]["profit_margins_by_industry_pct"]
        rd = self.earth_start["making_things"]["rd_share_of_sales_pct"]
        for c in self.companies:
            slug = c["slug"]
            a = c["earth_start_anchors"]
            for w in a["wages"]:
                src = countries[w["country"]]
                ref = src.get("mfg_monthly_earnings_usd") or src.get("mfg_hourly_labour_cost_eur")
                self.assertEqual((w["value"], w["unit"]), (ref["value"], ref["unit"]), slug)
            for e in a["country_electricity"]:
                src = countries[e["country"]]
                ref = src.get("business_electricity_usd_kwh") or src.get("industrial_electricity_eur_kwh_extax")
                self.assertEqual((e["value"], e["unit"]), (ref["value"], ref["unit"]), slug)
            if "us_state_industrial_electricity" in a:
                ue = a["us_state_industrial_electricity"]
                self.assertEqual(ue["value"], us_elec[ue["key"]]["value"], slug)
            m_key = a["sector_op_margin_pct"]["key"]
            self.assertEqual(a["sector_op_margin_pct"]["value"], margins[m_key]["value"], slug)
            r_key = a["sector_rd_pct_of_sales"]["key"]
            self.assertEqual(a["sector_rd_pct_of_sales"]["value"], rd[r_key]["value"], slug)


if __name__ == "__main__":
    unittest.main()
