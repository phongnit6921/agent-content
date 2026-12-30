"""Bounded pre-draft source research for projects requiring external citations."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from src.models.article import BrandVoiceConfig, FactSheet
from src.models.brief import ContentBrief
from src.stages.writing_policy import canonical_source_url
from src.stages.evidence_ledger import evidence_version, register_source
from src.utils.source_urls import extract_http_urls
from src.utils.text_norm import strip_vietnamese_accents


class SourceResearchIncomplete(ValueError):
    """Stop before paid drafting when required source material is unavailable."""


_VN_STOPWORDS: set[str] = {
    "co", "can", "khong", "ko", "la", "gi", "va", "cua", "cho", "khi", "nao",
    "luu", "y", "quan", "trong", "biet", "cach", "nhung", "cac", "mot", "so",
    "voi", "tai", "theo", "truoc", "sau", "hay", "de", "bi", "duoc", "nhu",
    "the", "nay", "do", "ve", "tu", "den", "ngoai", "chuan", "dat", "dung",
    "bao", "nhieu", "nen", "phai", "di", "lam", "ra", "vao", "len", "xuong",
    "tai", "sao", "chi", "tiet", "huong", "dan", "tong", "hop", "moi", "nhat",
    "hien", "hanh", "dich", "vu", "goi", "san", "pham",
}
_EN_STOPWORDS: set[str] = {
    "the", "and", "for", "with", "from", "that", "this", "before", "after",
    "test", "tests", "testing", "sample", "guide",
    "faq", "seo", "geo", "ymyl", "cta", "iso",
}
_VN_CENTRAL_GOV_DOMAINS: tuple[str, ...] = (
    "chinhphu.vn", "vbpl.vn", "boa.gov.vn", "quochoi.vn",
    "molisa.gov.vn", "baohiemxahoi.gov.vn", "congbao.chinhphu.vn",
)
_LOCAL_GOV_HINTS: tuple[str, ...] = ("ubnd",)


def _source_authority_tier(url: str) -> int:
    """Rank external sources: 4=International/Gov/Edu, 3=VN Central Gov, 2=VN Official/Edu, 1=Other."""
    host = _normalize_domain(url)
    if not host:
        return 0
    if any(host == d or host.endswith(f".{d}") for d in _VN_CENTRAL_GOV_DOMAINS):
        return 3
    if host.endswith(".gov.vn") and not any(hint in host for hint in _LOCAL_GOV_HINTS):
        return 3
    if host.endswith(".edu.vn"):
        return 2
    if any(hint in host for hint in _LOCAL_GOV_HINTS):
        return 1
    if not host.endswith(".vn"):
        if host.endswith((".gov", ".edu", ".int")):
            return 4
        return 3
    return 1
_REFERENCE_HEADING_MARKERS: tuple[str, ...] = (
    "tai lieu tham khao", "nguon tham khao", "references",
)
_MISATTRIBUTION_MARKERS: tuple[str, ...] = (
    "sai chu de", "sai ngu canh", "misattribution", "lac de",
    "khong ho tro", "khong lien quan", "nguon sai", "go link", "thay bang",
)


def _normalize_domain(raw: str) -> str:
    cleaned = (raw or "").strip().lower()
    if "://" in cleaned:
        cleaned = (urlsplit(cleaned).hostname or "").lower()
    return cleaned.lstrip(".").removeprefix("www.").split("/")[0].split(":")[0]


def _is_vietnamese_authority_domain(domain: str) -> bool:
    d = _normalize_domain(domain)
    if not d or d in ("gov.vn", "edu.vn"):
        return False
    return d.endswith(".vn")


def _extract_english_terms(brief: ContentBrief, *, exclude_brand: str = "") -> list[str]:
    """Extract English technical terms from parentheticals in brief entities."""
    brand_folded = strip_vietnamese_accents(exclude_brand or "").strip()
    terms: list[str] = []
    seen: set[str] = set()
    sources = [*brief.required_entities, brief.main_keyword, *brief.secondary_keywords]
    for raw in sources:
        for group in re.findall(r"\(([^()]{2,80})\)", raw or ""):
            for part in re.split(r"[–—,;:/|]", group):
                cand = part.strip()
                if not cand or not cand.isascii():
                    continue
                words = re.findall(r"[A-Za-z][A-Za-z0-9'-]*", cand)
                if not words:
                    continue
                lowered = " ".join(words).lower()
                if brand_folded and lowered == brand_folded:
                    continue
                if all(w.lower() in _EN_STOPWORDS or len(w) < 3 for w in words):
                    continue
                if lowered not in seen:
                    seen.add(lowered)
                    terms.append(" ".join(words))
    return terms


def _extract_topic_tokens(brief: ContentBrief, *, exclude_brand: str = "") -> tuple[set[str], set[str], set[str]]:
    """Return `(vn_main_tokens, vn_entity_tokens, en_core_tokens)` for topic relevance checks."""
    brand_tokens = set(re.findall(r"[a-z0-9]+", strip_vietnamese_accents(exclude_brand or "")))

    def _vn_tokens(text: str) -> set[str]:
        folded = strip_vietnamese_accents(text or "")
        return {
            t for t in re.findall(r"[a-z]{2,}", folded)
            if t not in _VN_STOPWORDS and t not in brand_tokens
        }

    vn_main = _vn_tokens(brief.main_keyword)
    for kw in brief.secondary_keywords:
        vn_main.update(_vn_tokens(kw))
    vn_entities: set[str] = set()
    for ent in brief.required_entities:
        vn_entities.update(_vn_tokens(re.sub(r"\([^)]*\)", "", ent)))

    en_core: set[str] = set()
    for phrase in _extract_english_terms(brief, exclude_brand=exclude_brand):
        for w in re.findall(r"[a-z]{3,}", phrase.lower()):
            if w not in _EN_STOPWORDS and w not in brand_tokens:
                en_core.add(w)
    return vn_main, vn_entities, en_core


def _is_vietnamese_text(url: str, title: str, text: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    if host.endswith(".vn"):
        return True
    body_sample = (text or "").strip()[:1500]
    sample = body_sample if body_sample else (title or "")
    accented = re.findall(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", sample.lower())
    return len(accented) >= 3


def _candidate_title_score(url: str, title: str, vn_main: set[str], en_core: set[str]) -> float:
    haystack_vn = strip_vietnamese_accents(f"{title} {url}")
    haystack_tokens = set(re.findall(r"[a-z0-9]{2,}", haystack_vn))
    score = float(len(vn_main & haystack_tokens) * 2 + len(en_core & haystack_tokens) * 3)
    return score


def _primary_subject_clause(main_keyword: str) -> str:
    """Return the core subject clause before ':' / '–' / '|' when it carries meaningful tokens."""
    raw = " ".join((main_keyword or "").split()).strip()
    if not raw:
        return ""
    head = re.split(r"[:–—|]", raw, maxsplit=1)[0].strip()
    head_tokens = [
        t for t in re.findall(r"[a-z]{2,}", strip_vietnamese_accents(head))
        if t not in _VN_STOPWORDS
    ]
    return head if len(head_tokens) >= 2 else raw


def _extract_core_vn_phrases(brief: ContentBrief, *, exclude_brand: str = "") -> set[str]:
    """Extract contiguous 2-word Vietnamese topic phrases from the primary subject."""
    brand_tokens = set(re.findall(r"[a-z0-9]+", strip_vietnamese_accents(exclude_brand or "")))

    def _bigrams(text: str) -> set[str]:
        words = re.findall(r"[a-z]{2,}", strip_vietnamese_accents(text or ""))
        phrases: set[str] = set()
        for idx in range(len(words) - 1):
            a, b = words[idx], words[idx + 1]
            if a in _VN_STOPWORDS or b in _VN_STOPWORDS or a in brand_tokens or b in brand_tokens:
                continue
            phrases.add(f"{a} {b}")
        return phrases

    primary_clause = _primary_subject_clause(brief.main_keyword)
    phrases = _bigrams(primary_clause)
    if not phrases and brief.required_entities:
        first_ent = re.sub(r"\([^)]*\)", "", brief.required_entities[0] or "").strip()
        phrases = _bigrams(first_ent)
    return phrases


def _is_bare_domain_url(url: str) -> bool:
    parsed = urlsplit((url or "").strip())
    return bool(parsed.hostname) and not (parsed.path or "").strip("/") and not parsed.query


_VN_TO_EN_TOPIC_BRIDGE: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("sieu am o bung", ("abdominal", "ultrasound", "sonography")),
    ("sieu am bung", ("abdominal", "ultrasound", "sonography")),
    ("sieu am", ("ultrasound", "sonography")),
    ("nhin an", ("fasting",)),
    ("xet nghiem mau", ("blood", "hematology", "cbc")),
    ("cong thuc mau", ("blood", "hematology", "cbc")),
    ("lay mau", ("blood", "phlebotomy")),
    ("xet nghiem nuoc tieu", ("urinalysis", "urine")),
    ("nuoc tieu", ("urinalysis", "urine")),
    ("tat khuc xa", ("refractive", "vision", "myopia", "astigmatism", "eye")),
    ("can thi", ("myopia", "refractive", "vision")),
    ("vien thi", ("hyperopia", "refractive", "vision")),
    ("loan thi", ("astigmatism", "refractive", "vision")),
    ("do thi luc", ("vision", "visual", "acuity", "eye", "refractive")),
    ("kham mat", ("vision", "eye", "ophthalmology", "refractive")),
    ("viem gan b", ("hepatitis", "hbv", "hbsab", "hbsag")),
    ("khang the viem gan b", ("hepatitis", "hbv", "hbsab")),
    ("viem gan c", ("hepatitis", "hcv")),
    ("chuc nang gan", ("liver", "hepatic", "alt", "ast")),
    ("men gan", ("liver", "hepatic", "alt", "ast")),
    ("gan nhiem mo", ("liver", "steatosis", "fatty")),
    ("chuc nang than", ("kidney", "renal", "creatinine", "egfr", "ckd")),
    ("benh than", ("kidney", "renal", "ckd", "egfr")),
    ("tre em", ("pediatric", "pediatrics", "child", "children", "adolescent")),
    ("hoc sinh", ("pediatric", "child", "children", "adolescent", "school")),
    ("nhi khoa", ("pediatric", "pediatrics", "child", "children")),
    ("kham suc khoe tong quat", ("checkup", "preventive", "screening", "periodicity")),
    ("kham dinh ky", ("preventive", "screening", "periodicity", "checkup")),
    ("noi soi dai trang", ("colonoscopy", "bowel")),
    ("noi soi da day", ("endoscopy", "gastroscopy", "gastrointestinal")),
    ("noi soi tieu hoa", ("endoscopy", "gastrointestinal")),
    ("tam soat ung thu", ("cancer", "oncology", "screening", "carcinoma")),
    ("ung thu", ("cancer", "oncology", "carcinoma", "tumor")),
    ("dot quy", ("stroke", "cerebrovascular")),
    ("tim mach", ("cardiovascular", "heart", "coronary", "cardiac")),
    ("tuyen giap", ("thyroid", "tsh", "ft4")),
    ("tieu duong", ("diabetes", "glucose", "hba1c")),
    ("dai thao duong", ("diabetes", "glucose", "hba1c")),
    ("duong huyet", ("glucose", "diabetes", "glycemic")),
    ("mo mau", ("cholesterol", "lipid", "triglyceride", "dyslipidemia")),
    ("huyet ap", ("hypertension", "pressure")),
    ("loang xuong", ("osteoporosis", "dexa", "bone")),
    ("phu khoa", ("gynecology", "cervical", "hpv", "pap")),
    ("co tu cung", ("cervical", "hpv", "pap")),
    ("tuyen vu", ("breast", "mammography", "mammogram")),
    ("tiem chung", ("vaccine", "vaccination", "immunization")),
    ("vac xin", ("vaccine", "vaccination", "immunization")),
    ("dinh duong", ("nutrition", "nutritional", "growth")),
    ("thua can", ("overweight", "obesity", "bmi")),
    ("beo phi", ("obesity", "overweight", "bmi")),
    ("suy dinh duong", ("malnutrition", "undernutrition", "growth")),
    ("cong huong tu", ("mri", "magnetic", "resonance")),
    ("cat lop vi tinh", ("tomography",)),
    ("ho hap", ("respiratory", "pulmonary", "lung")),
    ("tieu hoa", ("gastrointestinal", "digestive")),
    ("co xuong khop", ("musculoskeletal", "arthritis", "orthopedic")),
    ("vi chat", ("micronutrient", "vitamin", "deficiency")),
    ("tien hon nhan", ("premarital", "preconception", "thalassemia")),
    ("sang loc so sinh", ("newborn", "neonatal", "screening")),
    ("sang loc truoc sinh", ("prenatal", "screening")),
    ("iso 15189", ("iso", "15189", "laboratory", "accreditation")),
)


def _extract_bridged_en_tokens(brief: ContentBrief, *, exclude_brand: str = "") -> set[str]:
    """Map Vietnamese clinical/domain phrases in the brief to English equivalents for source checks."""
    brand_tokens = set(re.findall(r"[a-z0-9]+", strip_vietnamese_accents(exclude_brand or "")))
    parts: list[str] = [
        brief.main_keyword or "",
        *(brief.secondary_keywords or ()),
        *(brief.required_entities or ()),
        *(h.text for h in (brief.heading_outline or ()) if getattr(h, "text", "")),
        *(brief.paa_questions_to_answer or ()),
    ]
    folded = " " + " ".join(re.findall(r"[a-z0-9]+", strip_vietnamese_accents(" ".join(parts)))) + " "
    bridged: set[str] = set()
    for vn_phrase, en_words in _VN_TO_EN_TOPIC_BRIDGE:
        if f" {vn_phrase} " in folded:
            for w in en_words:
                if w not in _EN_STOPWORDS and w not in brand_tokens:
                    bridged.add(w)
    return bridged


def _audience_mismatch(title: str, text: str, brief: ContentBrief) -> bool:
    """Reject clear population mismatches; shared physiology sources remain eligible."""
    subject = strip_vietnamese_accents(brief.main_keyword).lower()
    children = any(term in subject for term in ("tre em", "hoc sinh", "pediatric", "children", "child health"))
    if not children:
        return False
    source_subject = strip_vietnamese_accents(title + " " + text[:350]).lower()
    incompatible = ("tien hon nhan", "premarital", "bariatric", "hemodialysis", "haemodialysis", "chay than")
    return any(term in source_subject and term not in subject for term in incompatible)


def _is_source_relevant(
    url: str,
    title: str,
    text: str,
    brief: ContentBrief,
    *,
    exclude_brand: str = "",
) -> tuple[bool, float]:
    """Verify scraped SERP page actually discusses the article's topic before storing it."""
    if _audience_mismatch(title, text, brief):
        return False, 0.0
    vn_main, vn_entities, en_core = _extract_topic_tokens(brief, exclude_brand=exclude_brand)
    all_vn = vn_main | vn_entities
    title_url_folded = strip_vietnamese_accents(f"{title} {url}")
    body_folded = strip_vietnamese_accents(text)
    title_tokens = set(re.findall(r"[a-z0-9]{2,}", title_url_folded))
    body_tokens = set(re.findall(r"[a-z0-9]{2,}", body_folded))
    combined_tokens = title_tokens | body_tokens

    if _is_vietnamese_text(url, title, text):
        if not all_vn:
            return True, 1.0
        core_phrases = _extract_core_vn_phrases(brief, exclude_brand=exclude_brand)
        if core_phrases:
            norm_doc = " " + " ".join(re.findall(r"[a-z0-9]+", f"{title_url_folded} {body_folded}")) + " "
            norm_title = " " + " ".join(re.findall(r"[a-z0-9]+", title_url_folded)) + " "
            phrase_hits = sum(1 for p in core_phrases if f" {p} " in norm_doc)
            title_phrase_hits = sum(1 for p in core_phrases if f" {p} " in norm_title)
            min_phrase_hits = min(2, len(core_phrases))
            if phrase_hits < min_phrase_hits and title_phrase_hits < 1:
                return False, 0.0
        main_hits = len(vn_main & combined_tokens)
        entity_hits = len(all_vn & combined_tokens)
        title_hits = len(all_vn & title_tokens)
        min_needed = 2 if len(vn_main) >= 2 else 1
        relevant = main_hits >= min_needed or (main_hits >= 1 and entity_hits >= 2) or title_hits >= min_needed
        return relevant, float(title_hits * 3 + main_hits * 2 + entity_hits)

    # Non-Vietnamese / international source
    en_terms = en_core | _extract_bridged_en_tokens(brief, exclude_brand=exclude_brand)
    if en_terms:
        en_title_hits = len(en_terms & title_tokens)
        en_body_hits = len(en_terms & body_tokens)
        relevant = en_title_hits >= 1 or en_body_hits >= 1
        return relevant, float(en_title_hits * 4 + en_body_hits * 2)

    # Brief provided no English terminology to cross-check against an English source
    return True, 0.2


def extract_flagged_source_urls(
    qa_report_paths: list[str] | None = None,
    revision_notes: list[str] | None = None,
) -> set[str]:
    """Collect canonical external URLs previously flagged by QA as off-topic or misattributed."""
    flagged: set[str] = set()
    for raw_path in qa_report_paths or []:
        try:
            path = Path(raw_path)
            if not path.is_file():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        for flag in data.get("hallucination_flags") or []:
            issue_folded = strip_vietnamese_accents(str(flag.get("issue") or ""))
            if any(marker in issue_folded for marker in _MISATTRIBUTION_MARKERS):
                blob = f"{flag.get('claim_in_article', '')} {flag.get('kb_evidence', '')}"
                for u in extract_http_urls(blob):
                    key = canonical_source_url(u)
                    if key:
                        flagged.add(key)

    for note in revision_notes or []:
        note_folded = strip_vietnamese_accents(note or "")
        if any(marker in note_folded for marker in _MISATTRIBUTION_MARKERS):
            for u in extract_http_urls(note or ""):
                key = canonical_source_url(u)
                if key:
                    flagged.add(key)
    return flagged


def _plan_search_queries(
    brief: ContentBrief,
    extra_domains: list[str],
    *,
    exclude_brand: str = "",
) -> list[str]:
    """Build <= 4 bounded SERP queries matching domain language (VN gov/hospitals + EN terms)."""
    entities = [re.sub(r"\([^)]*\)", "", e).strip() for e in brief.required_entities]
    named_documents: list[str] = []
    for entity in entities:
        match = re.search(r"ISO\s*\d{4,5}(?::\d{4})?|(?:Luật|Thông tư|Nghị định)[^;]{0,100}", entity, re.I)
        if match:
            named_documents.append(match.group(0).strip())

    core_subject = _primary_subject_clause(brief.main_keyword)
    vn_search_keyword = core_subject if len((brief.main_keyword or "").split()) > 12 else brief.main_keyword
    primary_anchor = (entities[0] if entities else "") or core_subject
    anchor_tokens = {
        t for t in re.findall(r"[a-z]{2,}", strip_vietnamese_accents(primary_anchor))
        if t not in _VN_STOPWORDS
    }

    topics = list(dict.fromkeys([
        t for t in [vn_search_keyword, *entities[:2], *brief.secondary_keywords[:1]]
        if t and t.strip()
    ]))

    vn_authority_domains: list[str] = []
    en_authority_domains: list[str] = []
    main_kw_folded = strip_vietnamese_accents(brief.main_keyword or "")
    wants_iso = "iso" in main_kw_folded.split()
    for raw in extra_domains:
        d = _normalize_domain(raw)
        if not d or d in ("gov.vn", "gov", "edu.vn", "edu", "int"):
            continue
        if _is_vietnamese_authority_domain(d):
            if d not in vn_authority_domains:
                vn_authority_domains.append(d)
        else:
            if d == "iso.org" and not wants_iso:
                continue
            if d not in en_authority_domains:
                en_authority_domains.append(d)

    english_terms = _extract_english_terms(brief, exclude_brand=exclude_brand)

    planned: list[str] = []

    def _add(query: str) -> None:
        q = " ".join(query.split()).strip()
        if q and q not in planned and len(planned) < 4:
            planned.append(q)

    # 1. Project-configured international authority domains with English terms
    if en_authority_domains and english_terms:
        en_query_terms = " ".join(english_terms[:2])
        en_site_clause = "(" + " OR ".join(f"site:{d}" for d in en_authority_domains[:6]) + ")"
        _add(f"{en_query_terms} {en_site_clause}")

    # 2. Project-configured Vietnamese authority domains
    if vn_authority_domains:
        vn_site_clause = "(" + " OR ".join(f"site:{d}" for d in vn_authority_domains[:4]) + ")"
        _add(f"{vn_search_keyword} {vn_site_clause}")

    # 3. Vietnamese central government portals (generic, non-industry-specific)
    central_gov_clause = "(" + " OR ".join(f"site:{d}" for d in ("chinhphu.vn", "vbpl.vn", "boa.gov.vn", "congbao.chinhphu.vn")) + ")"
    _add(f"{vn_search_keyword} {central_gov_clause}")

    # 4. Named legal/standard document or general gov.vn fallback
    if named_documents:
        _add(f"{named_documents[0]} site:gov.vn")
    else:
        _add(f"{vn_search_keyword} site:gov.vn")
    for topic in topics[1:]:
        topic_tokens = {
            t for t in re.findall(r"[a-z]{2,}", strip_vietnamese_accents(topic))
            if t not in _VN_STOPWORDS
        }
        if primary_anchor and anchor_tokens and not (topic_tokens & anchor_tokens):
            _add(f"{primary_anchor} {topic} site:gov.vn")
        else:
            _add(f"{topic} site:gov.vn")

    return planned[:4]


def research_external_sources(runtime, brief: ContentBrief, sheet: FactSheet, voice: BrandVoiceConfig,
                              *, candidate_markdown: str = "",
                              excluded_urls: set[str] | None = None) -> None:
    from src.stages.claim_verification import _collect_authority_domains, _excerpt, is_primary_source
    if sheet.project_id != runtime.project.id or sheet.slug != brief.slug:
        raise ValueError("Source research project/article mismatch.")

    excluded_keys = {canonical_source_url(u) for u in (excluded_urls or set()) if canonical_source_url(u)}
    source_ctx = runtime.load_source_context()
    extra_domains = _collect_authority_domains(voice)
    excluded_domains = source_ctx.competitor_domains
    # Revalidate cached excerpts too; old weak research must not satisfy the source gate.
    kept_sources = [s for s in sheet.research_sources
                    if not _audience_mismatch(s.title, s.content_text or s.excerpt, brief)
                    and is_primary_source(s.url, runtime.project.domain,
                        extra_authority_domains=extra_domains, excluded_domains=excluded_domains)]
    sheet.research_sources = kept_sources
    if excluded_keys:
        kept_sources = [s for s in sheet.research_sources if canonical_source_url(s.url) not in excluded_keys]
        sheet.research_sources = kept_sources

    if not voice.min_external_sources:
        return

    # Old articles can have no research ledger. Keep existing evidence and top it up.
    existing = {canonical_source_url(s.url) for s in sheet.research_sources if len(s.excerpt.strip()) >= 120}
    target_sources = voice.min_external_sources
    if len(existing) >= voice.min_external_sources:
        return
    sheet.verification_warnings = [w for w in sheet.verification_warnings if not w.startswith("[NGUỒN NGOÀI]")]
    warnings = sheet.verification_warnings
    try:
        source_ctx = runtime.load_source_context()
        extra_domains = _collect_authority_domains(voice)
        excluded_domains = source_ctx.competitor_domains
        exclude_brand = source_ctx.project_slug or runtime.project.slug
        search = runtime.connector_factory.create("dataforseo", project_slug_or_id=runtime.project.id)
        scraper = runtime.connector_factory.create("scraper_psi", project_slug_or_id=runtime.project.id)
        pinned_keys: set[str] = set()
        urls: dict[str, tuple[str, str]] = {}
        # Prefer links already cited in a saved article or its factual source records.
        seed_text = candidate_markdown + "\n" + "\n".join(
            f.source_quote for f in sheet.verified_facts if f.source_type != "editorial_guardrail")
        for url in voice.reference_source_urls:
            # Bare domain roots (e.g. https://www.who.int/) configure authority search domains,
            # not specific article pages to scrape directly.
            if _is_bare_domain_url(url):
                continue
            key = canonical_source_url(url)
            if key and key not in excluded_keys and is_primary_source(
                url,
                runtime.project.domain,
                extra_authority_domains=extra_domains,
                excluded_domains=excluded_domains,
            ):
                urls.setdefault(key, (url, "Nguồn tham khảo"))
                pinned_keys.add(key)
            else:
                warnings.append(f"[NGUỒN NGOÀI] URL chưa thuộc nhóm nguồn chính thức được hỗ trợ: {url}")
        for url in extract_http_urls(seed_text):
            key = canonical_source_url(url)
            if key and key not in excluded_keys and is_primary_source(
                url,
                runtime.project.domain,
                extra_authority_domains=extra_domains,
                excluded_domains=excluded_domains,
            ):
                urls.setdefault(key, (url, "Nguồn tham khảo"))

        # Read pinned sources first; perform searches lazily only while evidence is missing.
        planned_queries = (_plan_search_queries(brief, extra_domains, exclude_brand=exclude_brand)
                           if search.has_live_serp_provider() else [])
        def _search_candidates():
            for query in planned_queries[:4]:
                try:
                    results = search.get_serp_top10([query], location_code=runtime.project.location_code, lang=runtime.project.language)
                    for result in results.values():
                        for item in result.organic_results[:6]:
                            key = canonical_source_url(item.url)
                            parsed = urlsplit(item.url)
                            search_redirect = (parsed.hostname in ("google.com", "www.google.com")
                                               and parsed.path in ("/url", "/goto"))
                            if key and key not in excluded_keys and (
                                is_primary_source(
                                    item.url,
                                    runtime.project.domain,
                                    extra_authority_domains=extra_domains,
                                    excluded_domains=excluded_domains,
                                )
                                or search_redirect
                            ):
                                urls.setdefault(key, (item.url, item.title))
                except Exception as exc:
                    warnings.append(f"[NGUỒN NGOÀI] Tìm kiếm chưa thành công ({type(exc).__name__}); tiếp tục thử các URL có sẵn.")
        if not search.has_live_serp_provider():
            warnings.append("[NGUỒN NGOÀI] Chưa có kết nối tìm kiếm; hãy cấu hình Serper hoặc DataForSEO trong Dự án → Kết nối dịch vụ. Vẫn thử đọc các URL có sẵn.")

        vn_main, _, en_core = _extract_topic_tokens(brief, exclude_brand=exclude_brand)
        def _rank_candidate(kv: tuple[str, tuple[str, str]]) -> tuple[int, int, int, float]:
            t_score = _candidate_title_score(kv[1][0], kv[1][1], vn_main, en_core)
            return (
                1 if kv[0] in pinned_keys else 0,
                1 if t_score > 0 else 0,
                _source_authority_tier(kv[1][0]),
                t_score,
            )

        def _ordered_candidates():
            yield from sorted(urls.items(), key=_rank_candidate, reverse=True)
            known = set(urls)
            _search_candidates()
            yield from sorted(((k, v) for k, v in urls.items() if k not in known),
                              key=_rank_candidate, reverse=True)

        attempted = 0
        for key, (url, title) in _ordered_candidates():
            if key in existing or key in excluded_keys:
                continue
            if attempted >= 20:
                break
            attempted += 1
            try:
                is_pinned = key in pinned_keys
                if not is_primary_source(
                    url,
                    runtime.project.domain,
                    extra_authority_domains=extra_domains,
                    excluded_domains=excluded_domains,
                ):
                    resolver = getattr(scraper, "resolve_source_url", None)
                    if not callable(resolver):
                        warnings.append("[NGUỒN NGOÀI] Bộ đọc chưa hỗ trợ xác định trang đích của liên kết tìm kiếm.")
                        continue
                    url = resolver(url)
                    if not is_primary_source(
                        url,
                        runtime.project.domain,
                        extra_authority_domains=extra_domains,
                        excluded_domains=excluded_domains,
                    ):
                        continue
                    key = canonical_source_url(url)
                    if key in existing or key in excluded_keys:
                        continue
                text = scraper.extract_clean_markdown(url)
                if _audience_mismatch(title, text, brief):
                    warnings.append(f"[NGUỒN NGOÀI] Bỏ qua nguồn khác đối tượng của bài viết: {url}")
                    continue
                if not is_pinned:
                    relevant, _rel_score = _is_source_relevant(
                        url, title, text, brief, exclude_brand=exclude_brand
                    )
                    if not relevant:
                        warnings.append(f"[NGUỒN NGOÀI] Bỏ qua nguồn không khớp chủ đề bài viết: {url}")
                        continue
                excerpt = _excerpt(text, brief.main_keyword + " " + " ".join(brief.secondary_keywords), max_chars=4200)
                if len(excerpt.strip()) >= 120:
                    register_source(sheet, url=url, title=title, text=text, excerpt=excerpt)
                    existing.add(key)
                else:
                    warnings.append(f"[NGUỒN NGOÀI] Nội dung quá ngắn hoặc không đọc được: {url}")
                if len(existing) >= target_sources:
                    break
            except Exception as exc:
                warnings.append(f"[NGUỒN NGOÀI] Không đọc được nội dung ({type(exc).__name__}): {url}")
        if len(existing) < voice.min_external_sources:
            warnings.append(f"[NGUỒN NGOÀI] Chỉ đọc được {len(existing)}/{voice.min_external_sources} nguồn; không tự bịa nguồn để đủ số lượng.")
    except Exception as exc:
        warnings.append(f"[NGUỒN NGOÀI] Kết nối nghiên cứu chưa sẵn sàng ({type(exc).__name__}); giữ yêu cầu kiểm tra nguồn.")


def require_research_sources(sheet: FactSheet, voice: BrandVoiceConfig) -> None:
    count = len({canonical_source_url(s.url) for s in sheet.research_sources if len(s.excerpt.strip()) >= 120} - {""})
    if count < voice.min_external_sources:
        detail = " ".join(w for w in sheet.verification_warnings if w.startswith("[NGUỒN NGOÀI]"))
        raise SourceResearchIncomplete(
            f"Chưa viết/sửa bài: mới đọc được {count}/{voice.min_external_sources} nguồn tham khảo bắt buộc. "
            "Kiểm tra kết nối tìm kiếm hoặc bổ sung URL nguồn có thẩm quyền trong kho tài liệu, rồi tiếp tục xử lý. " + detail)


def supplement_claim_sources(runtime, brief: ContentBrief, sheet: FactSheet,
                             claims: list[str], *, allow_project: bool = False) -> bool:
    """Stage 8 evidence service: bounded extra research for exact unresolved claims only."""
    from src.stages.claim_verification import _collect_authority_domains, _excerpt, is_primary_source
    from src.stages.evidence_ledger import begin_research_attempt

    if sheet.project_id != runtime.project.id or sheet.slug != brief.slug:
        raise ValueError("Claim research project/article mismatch.")
    if not claims:
        return False
    before = evidence_version(sheet)
    ctx, voice = runtime.load_source_context(), runtime.load_brand_voice()
    authorities = _collect_authority_domains(voice)
    policy = json.dumps([authorities, ctx.competitor_domains, allow_project], sort_keys=True)
    existing = {canonical_source_url(s.url) for s in sheet.research_sources}
    try:
        search = runtime.connector_factory.create("dataforseo", project_slug_or_id=runtime.project.id)
        scraper = runtime.connector_factory.create("scraper_psi", project_slug_or_id=runtime.project.id)
        candidates = list(dict.fromkeys(u for claim in claims for u in extract_http_urls(claim)))
        if search.has_live_serp_provider():
            domains = list(dict.fromkeys(["gov.vn", *authorities, "iso.org"]))[:4]
            restriction = "(" + " OR ".join(f"site:{d}" for d in domains) + ")"
            queries = list(dict.fromkeys(claim[:170] + " " + restriction for claim in claims))[:3]
            for query in queries:
                if not begin_research_attempt(sheet, "claim-query:" + query + policy):
                    continue
                result = search.get_serp_top10([query], location_code=runtime.project.location_code,
                                               lang=runtime.project.language)
                for serp in result.values():
                    candidates.extend(item.url for item in serp.organic_results[:4])
        query = "\n".join(claims)
        attempted = 0
        for url in dict.fromkeys(candidates):
            key = canonical_source_url(url)
            if key in existing or not is_primary_source(url, runtime.project.domain,
                    allow_project=allow_project, extra_authority_domains=authorities,
                    excluded_domains=ctx.competitor_domains):
                continue
            if attempted >= 6:
                break
            if not begin_research_attempt(sheet, "claim-url:" + key + policy):
                continue
            attempted += 1
            try:
                text = scraper.extract_clean_markdown(url)
                excerpt = _excerpt(text, query, max_chars=4200)
                if excerpt:
                    register_source(sheet, url=url, title=url, text=text, excerpt=excerpt)
                    existing.add(key)
            except Exception:
                sheet.verification_warnings.append(f"Không đọc được nguồn bổ sung cho claim: {url}")
    except Exception:
        sheet.verification_warnings.append("Không lấy được nguồn bổ sung; giữ trạng thái chưa xác minh.")
    return evidence_version(sheet) != before


_PER_SOURCE_INSTRUCTION = (
    "Chỉ dẫn thông tin được đoạn nguồn hỗ trợ; gom link nguồn vào mục "
    "'## Tài liệu tham khảo' cuối bài (mỗi URL đúng 1 lần), không chèn lặp trong thân bài."
)


def _trim_at_word_boundary(text: str, limit: int) -> str:
    if limit <= 0 or not text:
        return ""
    if len(text) <= limit:
        return text
    cut = text[:limit].rstrip()
    last_space = cut.rfind(" ")
    if last_space >= int(limit * 0.6):
        cut = cut[:last_space].rstrip()
    return cut


def research_sources_prompt(
    sheet: FactSheet,
    *,
    max_chars: int | None = None,
    query: str = "",
) -> str:
    """Format fetched external research sources, optionally bounding total length while keeping all URLs."""
    sources = list(sheet.research_sources or [])
    if not sources:
        return ""

    from src.stages.claim_verification import _excerpt
    # Select from the stored page, not an already truncated topic excerpt.
    excerpts_raw = [(_excerpt(s.content_text, query, max_chars=4200)
                     if query and s.content_text else s.excerpt) or s.excerpt for s in sources]
    full_rendered = "\n\n".join(
        f"[NGUỒN NGOÀI ĐÃ ĐỌC: {s.source_id or s.title}] {s.url}\n{excerpt}\n{_PER_SOURCE_INSTRUCTION}"
        for s, excerpt in zip(sources, excerpts_raw)
    )
    if max_chars is None or len(full_rendered) <= max_chars:
        return full_rendered

    from src.stages.claim_verification import _excerpt

    shared_note = f"[HƯỚNG DẪN NGUỒN NGOÀI] {_PER_SOURCE_INSTRUCTION}"
    headers = [f"[NGUỒN NGOÀI ĐÃ ĐỌC: {s.title}] {s.url}" for s in sources]
    excerpts_raw = [text.strip() for text in excerpts_raw]

    # Reserve overhead for shared instruction, per-source headers, and separators
    include_note = max_chars >= len(shared_note) + sum(len(h) + 2 for h in headers)
    fixed_overhead = (len(shared_note) + 2 if include_note else 0) + sum(
        len(h) + 1 for h in headers
    ) + max(0, len(headers) - 1) * 2
    excerpt_budget = max(0, max_chars - fixed_overhead)

    # Water-filling allocation: short excerpts keep 100% and donate unused budget to longer ones
    n = len(sources)
    budgets = [0] * n
    remaining = excerpt_budget
    for pos, idx in enumerate(sorted(range(n), key=lambda i: len(excerpts_raw[i]))):
        left = n - pos
        fair = remaining // left
        alloc = min(len(excerpts_raw[idx]), fair)
        budgets[idx] = alloc
        remaining -= alloc

    blocks: list[str] = [shared_note] if include_note else []
    for idx, (header, raw_excerpt) in enumerate(zip(headers, excerpts_raw)):
        slot = budgets[idx]
        if not raw_excerpt or slot <= 0:
            blocks.append(header)
            continue
        if len(raw_excerpt) <= slot:
            chosen = raw_excerpt
        else:
            q = (query or "").strip() or sources[idx].title or sources[idx].url
            chosen = _excerpt(raw_excerpt, q, max_chars=slot).strip()
            if not chosen:
                chosen = _trim_at_word_boundary(raw_excerpt, slot)
        blocks.append(f"{header}\n{chosen}" if chosen else header)

    rendered = "\n\n".join(blocks)
    if len(rendered) > max_chars:
        rendered = _trim_at_word_boundary(rendered, max_chars)
    return rendered


def audit_external_citations(html: str, sheet: FactSheet, domain: str, minimum: int) -> list[str]:
    host = (urlsplit(domain).hostname or "").lower().removeprefix("www.")
    cited = set()
    for tag in BeautifulSoup(html, "lxml").find_all("a", href=True):
        key = canonical_source_url(str(tag["href"]))
        if key and (urlsplit(key).hostname or "").removeprefix("www.") != host:
            cited.add(key)
    fetched = {canonical_source_url(s.url) for s in sheet.research_sources if len(s.excerpt.strip()) >= 120}
    errors = []
    unknown = sorted(cited - fetched)
    if unknown:
        errors.append("[EXTERNAL_SOURCES] URL trích dẫn chưa có trong bộ bằng chứng đã đọc: " + "; ".join(unknown[:5]))
    count = len(cited & (fetched - {""}))
    if count < minimum:
        errors.append(f"[EXTERNAL_SOURCES] Bài chỉ trích {count}/{minimum} URL nguồn ngoài đã đọc; cần bổ sung nguồn thật hỗ trợ nội dung. Link tự ghi hoặc lặp lại không được tính.")
    return errors


def audit_external_citation_style(html: str, domain: str, minimum: int) -> list[str]:
    """Enforce deduplicated end-of-article 'Tài liệu tham khảo' placement when external sources are required."""
    if not minimum:
        return []
    host = (urlsplit(domain).hostname or "").lower().removeprefix("www.")
    soup = BeautifulSoup(html or "", "lxml")
    external_tags = []
    for tag in soup.find_all("a", href=True):
        key = canonical_source_url(str(tag["href"]))
        if key and (urlsplit(key).hostname or "").removeprefix("www.") != host:
            external_tags.append((tag, key))
    if not external_tags:
        return []

    errors: list[str] = []
    counts = Counter(key for _, key in external_tags)
    repeated = [(u, c) for u, c in counts.items() if c >= 2]
    if repeated:
        preview = ", ".join(f"{u} ({c} lần)" for u, c in repeated[:3])
        errors.append(
            f"[CITATION_STYLE] Phát hiện link nguồn ngoài bị chèn lặp nhiều lần trong bài ({preview}). "
            "Mỗi URL nguồn chỉ liệt kê đúng 1 lần trong mục '## Tài liệu tham khảo' ở cuối bài."
        )

    # Full-article placement check (skip bare HTML fragments without H2 headings)
    headings = soup.find_all(["h2", "h3"])
    if soup.find("h2") is not None:
        ref_heading = None
        for h in headings:
            folded = strip_vietnamese_accents(h.get_text(" ", strip=True))
            if any(marker in folded for marker in _REFERENCE_HEADING_MARKERS):
                ref_heading = h
                break

        if ref_heading is None:
            errors.append(
                "[CITATION_STYLE] Chưa có mục '## Tài liệu tham khảo' ở cuối bài để gom toàn bộ link nguồn ngoài. "
                "Cần chuyển tất cả link nguồn ngoài ra khỏi thân bài vào mục '## Tài liệu tham khảo' (mỗi nguồn 1 dòng)."
            )
        else:
            # Verify no external links appear before the References heading (or in a later unrelated H2)
            in_ref_section = False
            misplaced_count = 0
            for elem in soup.find_all(["h1", "h2", "h3", "a"]):
                if elem is ref_heading:
                    in_ref_section = True
                    continue
                if elem.name == "h2" and in_ref_section:
                    in_ref_section = False
                    continue
                if elem.name == "a" and elem.has_attr("href"):
                    key = canonical_source_url(str(elem["href"]))
                    if key and (urlsplit(key).hostname or "").removeprefix("www.") != host and not in_ref_section:
                        misplaced_count += 1
            if misplaced_count > 0:
                errors.append(
                    f"[CITATION_STYLE] Còn {misplaced_count} link nguồn ngoài nằm rải trong thân bài thay vì gom vào mục '## Tài liệu tham khảo' ở cuối bài. "
                    "Hãy gỡ link nguồn inline '(Nguồn: [...](URL))' khỏi thân bài và đặt toàn bộ vào '## Tài liệu tham khảo'."
                )

    return errors
