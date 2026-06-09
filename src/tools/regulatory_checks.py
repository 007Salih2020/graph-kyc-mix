"""
Regulatory screening helpers for FATF, FATCA, and CRS.

These checks are designed for onboarding support workflows:
- FATF lists are refreshed from the public FATF website when reachable.
- FATCA and CRS results are operational indicators, not legal determinations.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import urljoin

import httpx

from src.config import get_settings

FATF_OVERVIEW_URL = "https://www.fatf-gafi.org/en/publications/High-risk-and-other-monitored-jurisdictions.html"
FATF_FALLBACK_FILE = Path(__file__).parent.parent.parent / "mock_data" / "fatf_lists.json"

_FATF_CACHE: Optional[dict] = None
_FATF_CACHE_EXPIRES_AT: Optional[datetime] = None

COUNTRY_ALIASES = {
    "AE": "AE",
    "AF": "AF",
    "ALGERIA": "DZ",
    "ANGOLA": "AO",
    "BOLIVIA": "BO",
    "BR": "BR",
    "BRITISH VIRGIN ISLANDS": "VG",
    "BULGARIA": "BG",
    "BURMA": "MM",
    "BY": "BY",
    "CAMEROON": "CM",
    "CD": "CD",
    "CF": "CF",
    "CIV": "CI",
    "CONGO, DEMOCRATIC REPUBLIC OF THE": "CD",
    "CONGO-KINSHASA": "CD",
    "COTE DIVOIRE": "CI",
    "COTE D'IVOIRE": "CI",
    "COTE D’IVOIRE": "CI",
    "CU": "CU",
    "DE": "DE",
    "DEMOCRATIC PEOPLE'S REPUBLIC OF KOREA": "KP",
    "DEMOCRATIC PEOPLES REPUBLIC OF KOREA": "KP",
    "DEMOCRATIC REPUBLIC OF THE CONGO": "CD",
    "DK": "DK",
    "DRC": "CD",
    "DZ": "DZ",
    "ER": "ER",
    "ET": "ET",
    "FR": "FR",
    "GBR": "GB",
    "GERMANY": "DE",
    "GN": "GN",
    "GNB": "GW",
    "GREAT BRITAIN": "GB",
    "GW": "GW",
    "HAITI": "HT",
    "HT": "HT",
    "IRAN": "IR",
    "IRN": "IR",
    "IRQ": "IQ",
    "ITALY": "IT",
    "IVORY COAST": "CI",
    "KENYA": "KE",
    "KOREA, DEMOCRATIC PEOPLE'S REPUBLIC OF": "KP",
    "KUWAIT": "KW",
    "KY": "KY",
    "LAO PEOPLE'S DEMOCRATIC REPUBLIC": "LA",
    "LAO PEOPLES DEMOCRATIC REPUBLIC": "LA",
    "LAOS": "LA",
    "LEBANON": "LB",
    "LIBYA": "LY",
    "MMR": "MM",
    "MONACO": "MC",
    "MYANMAR": "MM",
    "NAMIBIA": "NA",
    "NEPAL": "NP",
    "NICARAGUA": "NI",
    "NORTH KOREA": "KP",
    "PAPUA NEW GUINEA": "PG",
    "RUSSIAN FEDERATION": "RU",
    "RUSSIA": "RU",
    "RU": "RU",
    "SOUTH AFRICA": "ZA",
    "SOUTH SUDAN": "SS",
    "SYRIA": "SY",
    "SYRIAN ARAB REPUBLIC": "SY",
    "THE DEMOCRATIC REPUBLIC OF THE CONGO": "CD",
    "TURKEY": "TR",
    "UAE": "AE",
    "UK": "GB",
    "UNITED ARAB EMIRATES": "AE",
    "UNITED KINGDOM": "GB",
    "UNITED STATES": "US",
    "UNITED STATES OF AMERICA": "US",
    "US": "US",
    "USA": "US",
    "VENEZUELA": "VE",
    "VIET NAM": "VN",
    "VIETNAM": "VN",
    "VIRGIN ISLANDS (UK)": "VG",
    "YEMEN": "YE",
}

PEP_PUBLIC_FUNCTION_ROLES = [
    "Head of State or Government",
    "Minister",
    "Member of Parliament",
    "Senior Judge or Senior State Authority",
    "Ambassador",
    "State-Owned Enterprise Executive",
]


class _AnchorTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._active_href: Optional[str] = None
        self._active_text: list[str] = []
        self.anchors: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href")
        self._active_href = href
        self._active_text = []

    def handle_data(self, data: str) -> None:
        if self._active_href is not None:
            self._active_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or self._active_href is None:
            return
        text = " ".join(part.strip() for part in self._active_text if part.strip()).strip()
        if text:
            self.anchors.append((self._active_href, text))
        self._active_href = None
        self._active_text = []


class _CountrySectionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.capture = False
        self._active_href: Optional[str] = None
        self._active_text: list[str] = []
        self.countries: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "a" and self.capture:
            self._active_href = dict(attrs).get("href")
            self._active_text = []

    def handle_data(self, data: str) -> None:
        cleaned = data.strip()
        if not cleaned:
            return

        if cleaned == "Country":
            self.capture = True
            return

        if cleaned == "Topic" and self.capture:
            self.capture = False
            return

        if self.capture and self._active_href is not None:
            self._active_text.append(cleaned)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or self._active_href is None:
            return
        text = " ".join(self._active_text).strip()
        if text:
            self.countries.append(text)
        self._active_href = None
        self._active_text = []


def coerce_list(value: Any) -> list[str]:
    """Normalise list-like or comma-separated inputs into a flat string list."""
    if value is None:
        return []

    if isinstance(value, (list, tuple, set)):
        items: list[str] = []
        for item in value:
            items.extend(coerce_list(item))
        return items

    if isinstance(value, str):
        if not value.strip():
            return []
        return [part.strip() for part in re.split(r"[;,/|]", value) if part.strip()]

    return [str(value).strip()]


def normalise_country_code(value: Any) -> str:
    """Best-effort country normalisation to ISO alpha-2 codes."""
    if value is None:
        return ""

    raw = str(value).strip()
    if not raw:
        return ""

    compact = re.sub(r"\s+", " ", raw).strip().upper()
    if len(compact) == 2 and compact.isalpha():
        return compact

    return COUNTRY_ALIASES.get(compact, "")


def normalise_country_list(values: Any) -> list[str]:
    """Normalise and de-duplicate country values."""
    seen: set[str] = set()
    normalised: list[str] = []

    for value in coerce_list(values):
        code = normalise_country_code(value)
        if code and code not in seen:
            seen.add(code)
            normalised.append(code)

    return normalised


def get_current_nationalities(applicant_data: dict) -> list[str]:
    nationalities = normalise_country_list(applicant_data.get("nationalities"))
    if nationalities:
        return nationalities
    return normalise_country_list(applicant_data.get("nationality"))


def get_former_nationalities(applicant_data: dict) -> list[str]:
    return normalise_country_list(applicant_data.get("former_nationalities"))


def get_tax_residencies(applicant_data: dict) -> list[str]:
    residencies = normalise_country_list(applicant_data.get("tax_residencies"))
    if residencies:
        return residencies
    return normalise_country_list(applicant_data.get("tax_residency"))


def get_country_signals(applicant_data: dict) -> dict:
    """Return the country-coded profile used by downstream checks."""
    return {
        "current_nationalities": get_current_nationalities(applicant_data),
        "former_nationalities": get_former_nationalities(applicant_data),
        "tax_residencies": get_tax_residencies(applicant_data),
        "place_of_birth_country": normalise_country_code(applicant_data.get("place_of_birth_country")),
        "identification_country": normalise_country_code(
            applicant_data.get("national_id_country")
            or applicant_data.get("identification_issuing_country")
        ),
        "country_of_incorporation": normalise_country_code(applicant_data.get("country_of_incorporation")),
        "pep_country": normalise_country_code(applicant_data.get("pep_country")),
    }


def collect_country_exposures(applicant_data: dict) -> list[str]:
    """Collect the country values that should be screened against public risk lists."""
    signals = get_country_signals(applicant_data)
    combined = (
        signals["current_nationalities"]
        + signals["former_nationalities"]
        + signals["tax_residencies"]
    )
    for single_value in (
        signals["place_of_birth_country"],
        signals["identification_country"],
        signals["country_of_incorporation"],
        signals["pep_country"],
    ):
        if single_value:
            combined.append(single_value)
    return normalise_country_list(combined)


def _load_fatf_fallback() -> dict:
    with open(FATF_FALLBACK_FILE) as handle:
        return json.load(handle)


def _http_get_text(url: str) -> str:
    response = httpx.get(url, timeout=1.5, follow_redirects=True)
    response.raise_for_status()
    return response.text


def _extract_latest_fatf_links(html: str) -> dict[str, str]:
    parser = _AnchorTextParser()
    parser.feed(html)

    links: dict[str, str] = {}
    for href, text in parser.anchors:
        if "Jurisdictions under Increased Monitoring" in text and "increased_monitoring" not in links:
            links["increased_monitoring"] = urljoin(FATF_OVERVIEW_URL, href)
        if "High-Risk Jurisdictions subject to a Call for Action" in text and "call_for_action" not in links:
            links["call_for_action"] = urljoin(FATF_OVERVIEW_URL, href)

    if "call_for_action" not in links or "increased_monitoring" not in links:
        raise ValueError("Unable to find the latest FATF publication links")

    return links


def _extract_countries_from_publication(html: str) -> list[str]:
    parser = _CountrySectionParser()
    parser.feed(html)
    countries = [country.strip() for country in parser.countries if country.strip()]
    if not countries:
        raise ValueError("Unable to parse FATF publication country section")
    return countries


def _extract_date_from_url(url: str) -> str:
    match = re.search(r"(january|february|march|april|may|june|july|august|september|october|november|december)-(\d{4})", url, re.IGNORECASE)
    if not match:
        return ""
    month_name, year = match.groups()
    month_number = datetime.strptime(month_name.title(), "%B").month
    return f"{year}-{month_number:02d}"


def _build_country_entries(names: Iterable[str]) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    for name in names:
        country_code = normalise_country_code(name)
        entries.append(
            {
                "name": name,
                "country_code": country_code or "",
            }
        )
    return entries


def _refresh_fatf_lists() -> dict:
    html = _http_get_text(FATF_OVERVIEW_URL)
    latest_links = _extract_latest_fatf_links(html)

    call_html = _http_get_text(latest_links["call_for_action"])
    monitoring_html = _http_get_text(latest_links["increased_monitoring"])

    lists = {
        "source": "live_fatf",
        "source_url": FATF_OVERVIEW_URL,
        "source_date": _extract_date_from_url(latest_links["call_for_action"]) or datetime.now(timezone.utc).date().isoformat(),
        "call_for_action": _build_country_entries(_extract_countries_from_publication(call_html)),
        "increased_monitoring": _build_country_entries(_extract_countries_from_publication(monitoring_html)),
    }
    return lists


def get_fatf_lists(force_refresh: bool = False) -> dict:
    """Return the latest FATF public lists with a live fetch and local fallback."""
    global _FATF_CACHE, _FATF_CACHE_EXPIRES_AT

    now = datetime.now(timezone.utc)
    if not force_refresh and _FATF_CACHE and _FATF_CACHE_EXPIRES_AT and now < _FATF_CACHE_EXPIRES_AT:
        return _FATF_CACHE

    settings = get_settings()
    if settings.fatf_public_lists_enabled:
        try:
            _FATF_CACHE = _refresh_fatf_lists()
            _FATF_CACHE_EXPIRES_AT = now + timedelta(hours=12)
            return _FATF_CACHE
        except Exception:
            pass

    _FATF_CACHE = _load_fatf_fallback()
    _FATF_CACHE_EXPIRES_AT = now + timedelta(hours=12)
    return _FATF_CACHE


def assess_fatf_exposure(applicant_data: dict) -> dict:
    """Check all captured country exposures against the latest FATF public lists."""
    screening_countries = collect_country_exposures(applicant_data)
    lists = get_fatf_lists()

    call_for_action = {
        entry.get("country_code", ""): entry.get("name", "")
        for entry in lists.get("call_for_action", [])
        if entry.get("country_code")
    }
    increased_monitoring = {
        entry.get("country_code", ""): entry.get("name", "")
        for entry in lists.get("increased_monitoring", [])
        if entry.get("country_code")
    }

    call_hits = [
        {"country_code": code, "name": call_for_action[code]}
        for code in screening_countries
        if code in call_for_action
    ]
    monitoring_hits = [
        {"country_code": code, "name": increased_monitoring[code]}
        for code in screening_countries
        if code in increased_monitoring
    ]

    notes_parts = []
    if call_hits:
        notes_parts.append(
            "FATF call-for-action match: " + ", ".join(hit["country_code"] for hit in call_hits)
        )
    if monitoring_hits:
        notes_parts.append(
            "FATF increased-monitoring match: " + ", ".join(hit["country_code"] for hit in monitoring_hits)
        )
    if not notes_parts:
        notes_parts.append("No FATF-listed jurisdictions detected across captured country entries")

    return {
        "hit": bool(call_hits or monitoring_hits),
        "checked_countries": screening_countries,
        "call_for_action": call_hits,
        "increased_monitoring": monitoring_hits,
        "source": lists.get("source", "fallback"),
        "source_date": lists.get("source_date", ""),
        "notes": "; ".join(notes_parts),
    }


def normalise_form_type(value: Any) -> Optional[str]:
    if value is None:
        return None
    raw = str(value).strip().upper().replace(" ", "").replace("_", "").replace("-", "")
    if raw in ("", "NONE"):
        return None
    if raw == "W9":
        return "W-9"
    if raw in ("W8BEN", "WBEN8", "WBEN08"):
        return "W-8BEN"
    return str(value).strip().upper()


def assess_fatca_relevance(applicant_data: dict) -> dict:
    """
    Operational FATCA screening.

    This flags U.S. indicia and suggests the likely remediation form, but it does
    not replace a tax or legal determination.
    """
    signals = get_country_signals(applicant_data)
    us_indicia: list[str] = []

    if "US" in signals["current_nationalities"]:
        us_indicia.append("current U.S. nationality")
    if "US" in signals["former_nationalities"]:
        us_indicia.append("former U.S. nationality")
    if "US" in signals["tax_residencies"]:
        us_indicia.append("U.S. tax residency")
    if signals["place_of_birth_country"] == "US":
        us_indicia.append("U.S. place of birth")
    if signals["identification_country"] == "US":
        us_indicia.append("U.S.-issued identification document")

    is_us_person = "US" in signals["current_nationalities"] or "US" in signals["tax_residencies"]
    if is_us_person:
        status = "us_person"
        recommended_form = "W-9"
    elif us_indicia:
        status = "us_indicia_review"
        recommended_form = "W-8BEN"
    else:
        status = "not_relevant"
        recommended_form = None

    provided_form = normalise_form_type(applicant_data.get("fatca_form_type"))
    form_completed = bool(applicant_data.get("fatca_form_completed"))
    missing_required_form = bool(recommended_form) and (provided_form != recommended_form or not form_completed)

    if status == "not_relevant":
        notes = "No U.S. indicia detected for FATCA screening"
    else:
        notes = (
            f"FATCA screening flagged {status.replace('_', ' ')}"
            f" based on {', '.join(us_indicia)}; recommended form: {recommended_form}"
        )
        if missing_required_form:
            notes += "; required FATCA form is missing or incomplete"

    return {
        "status": status,
        "relevant": status != "not_relevant",
        "us_indicia": us_indicia,
        "recommended_form": recommended_form,
        "provided_form": provided_form,
        "form_completed": form_completed,
        "missing_required_form": missing_required_form,
        "notes": notes,
    }


def assess_crs_relevance(applicant_data: dict) -> dict:
    """
    Operational CRS screening.

    CRS relevance is inferred primarily from declared tax residencies. The result is
    a workflow signal used to request self-certification where needed.
    """
    tax_residencies = get_tax_residencies(applicant_data)
    non_us_residencies = [country for country in tax_residencies if country != "US"]
    self_cert_completed = bool(applicant_data.get("crs_self_certification_completed"))

    if not tax_residencies:
        return {
            "status": "insufficient_data",
            "relevant": False,
            "reportable_countries": [],
            "self_certification_completed": self_cert_completed,
            "missing_self_certification": False,
            "notes": "No tax residencies provided; CRS relevance could not be determined conclusively",
        }

    relevant = bool(non_us_residencies)
    missing_self_cert = relevant and not self_cert_completed

    if relevant:
        notes = "CRS screening flagged declared tax residencies: " + ", ".join(non_us_residencies)
        if missing_self_cert:
            notes += "; CRS self-certification is missing"
        status = "relevant"
    else:
        notes = "No non-U.S. tax residencies detected for CRS screening"
        status = "not_relevant"

    return {
        "status": status,
        "relevant": relevant,
        "reportable_countries": non_us_residencies,
        "self_certification_completed": self_cert_completed,
        "missing_self_certification": missing_self_cert,
        "notes": notes,
    }
