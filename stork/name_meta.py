"""Origin / meaning / script-form hints for given names.

Names are not translated like ordinary words — families keep a spelling, use a
cognate, or write it in another script. We store one meaning (English by
default) and localize common origin labels; RU/HE "pronunciation" holds a
written form when curated.
"""

from __future__ import annotations

from typing import Any

from stork.nicknames import format_nicknames, suggest_nicknames

# casefold spelling → etymology (English). Optional written forms per script.
# Keep this curated and honest — empty meaning is better than invented glosses.
_ETYMOLOGY: dict[str, dict[str, Any]] = {
    "noah": {
        "origin": "Hebrew",
        "meaning": "Rest / comfort. Biblical.",
        "forms": {"ru": "Ной", "he": "נח"},
    },
    "noa": {
        "origin": "Hebrew",
        "meaning": "Motion / movement. Biblical (feminine).",
        "forms": {"ru": "Ноа", "he": "נעה"},
    },
    "shai": {
        "origin": "Hebrew",
        "meaning": "Gift. Variants: Shay.",
        "forms": {"ru": "Шай", "he": "שי"},
    },
    "shay": {
        "origin": "Hebrew",
        "meaning": "Gift. Variants: Shai.",
        "forms": {"ru": "Шай", "he": "שי"},
    },
    "rivka": {
        "origin": "Hebrew",
        "meaning": "To bind / join. English: Rebecca.",
        "forms": {"ru": "Ривка", "he": "רבקה"},
    },
    "rebecca": {
        "origin": "Hebrew",
        "meaning": "To bind / join. Hebrew: Rivka.",
        "forms": {"ru": "Ребекка", "he": "רבקה"},
    },
    "rebekah": {
        "origin": "Hebrew",
        "meaning": "To bind / join. Hebrew: Rivka.",
        "forms": {"ru": "Ребекка", "he": "רבקה"},
    },
    "david": {
        "origin": "Hebrew",
        "meaning": "Beloved.",
        "forms": {"ru": "Давид", "he": "דוד"},
    },
    "daniel": {
        "origin": "Hebrew",
        "meaning": "God is my judge.",
        "forms": {"ru": "Даниэль", "he": "דניאל"},
    },
    "sarah": {
        "origin": "Hebrew",
        "meaning": "Princess / noblewoman.",
        "forms": {"ru": "Сара", "he": "שרה"},
    },
    "sara": {
        "origin": "Hebrew",
        "meaning": "Princess / noblewoman.",
        "forms": {"ru": "Сара", "he": "שרה"},
    },
    "miriam": {
        "origin": "Hebrew",
        "meaning": "Biblical; often linked to “bitter” or “beloved”.",
        "forms": {"ru": "Мирьям", "he": "מרים"},
    },
    "moses": {
        "origin": "Hebrew / Egyptian",
        "meaning": "Drawn out (of water). Hebrew: Moshe.",
        "forms": {"ru": "Моисей", "he": "משה"},
    },
    "moshe": {
        "origin": "Hebrew",
        "meaning": "Drawn out (of water). English: Moses.",
        "forms": {"ru": "Моше", "he": "משה"},
    },
    "alexander": {
        "origin": "Greek",
        "meaning": "Defender of men.",
        "forms": {"ru": "Александр", "he": "אלכסנדר"},
    },
    "alexandra": {
        "origin": "Greek",
        "meaning": "Defender of men.",
        "forms": {"ru": "Александра", "he": "אלכסנדרה"},
    },
    "sophia": {
        "origin": "Greek",
        "meaning": "Wisdom.",
        "forms": {"ru": "София", "he": "סופיה"},
    },
    "sofia": {
        "origin": "Greek",
        "meaning": "Wisdom.",
        "forms": {"ru": "София", "he": "סופיה"},
    },
    "rose": {
        "origin": "Latin",
        "meaning": "Rose (the flower).",
        "forms": {"ru": "Роуз", "he": "רוז"},
    },
    "rosa": {
        "origin": "Latin",
        "meaning": "Rose (the flower).",
        "forms": {"ru": "Роза", "he": "רוזה"},
    },
    "roza": {
        "origin": "Latin / Slavic",
        "meaning": "Rose (the flower).",
        "forms": {"ru": "Роза", "he": "רוזה"},
    },
    "roze": {
        "origin": "Latin",
        "meaning": "Rose. Related: Rose, Rosa, Roza.",
        "forms": {"ru": "Роуз", "he": "רוזה"},
    },
    "odet": {
        "origin": "French (Odette)",
        "meaning": "Wealth / prosperity.",
        "forms": {"ru": "Одет", "he": "אודט"},
    },
    "odette": {
        "origin": "French",
        "meaning": "Wealth / prosperity.",
        "forms": {"ru": "Одетт", "he": "אודט"},
    },
    "elizabeth": {
        "origin": "Hebrew",
        "meaning": "God is my oath. Hebrew: Elisheva.",
        "forms": {"ru": "Элизабет", "he": "אליזבת"},
    },
    "michael": {
        "origin": "Hebrew",
        "meaning": "Who is like God?",
        "forms": {"ru": "Михаил", "he": "מיכאל"},
    },
    "gabriel": {
        "origin": "Hebrew",
        "meaning": "God is my strength.",
        "forms": {"ru": "Габриэль", "he": "גבריאל"},
    },
    "raphael": {
        "origin": "Hebrew",
        "meaning": "God has healed.",
        "forms": {"ru": "Рафаэль", "he": "רפאל"},
    },
    "anna": {
        "origin": "Hebrew",
        "meaning": "Grace / favor. Related: Hannah, Chana.",
        "forms": {"ru": "Анна", "he": "אנה"},
    },
    "hana": {
        "origin": "Hebrew",
        "meaning": "Grace / favor. Variants: Hannah, Chana.",
        "forms": {"ru": "Хана", "he": "חנה"},
    },
    "hannah": {
        "origin": "Hebrew",
        "meaning": "Grace / favor.",
        "forms": {"ru": "Ханна", "he": "חנה"},
    },
    "chana": {
        "origin": "Hebrew",
        "meaning": "Grace / favor.",
        "forms": {"ru": "Хана", "he": "חנה"},
    },
    "emma": {
        "origin": "Germanic",
        "meaning": "Whole / universal.",
        "forms": {"ru": "Эмма", "he": "אמה"},
    },
    "olivia": {
        "origin": "Latin",
        "meaning": "Olive tree.",
        "forms": {"ru": "Оливия", "he": "אוליביה"},
    },
    "liam": {
        "origin": "Irish (from William)",
        "meaning": "Strong-willed warrior / resolute protector.",
        "forms": {"ru": "Лиам", "he": "ליאם"},
    },
    "william": {
        "origin": "Germanic",
        "meaning": "Resolute protector.",
        "forms": {"ru": "Уильям", "he": "ויליאם"},
    },
    "james": {
        "origin": "Hebrew (via Latin)",
        "meaning": "Supplanter. Related: Jacob, Yaakov.",
        "forms": {"ru": "Джеймс", "he": "ג'יימס"},
    },
    "jacob": {
        "origin": "Hebrew",
        "meaning": "Supplanter. Hebrew: Yaakov.",
        "forms": {"ru": "Джейкоб", "he": "יעקב"},
    },
    "yaakov": {
        "origin": "Hebrew",
        "meaning": "Supplanter. English: Jacob / James.",
        "forms": {"ru": "Яаков", "he": "יעקב"},
    },
    "joseph": {
        "origin": "Hebrew",
        "meaning": "He will add. Hebrew: Yosef.",
        "forms": {"ru": "Джозеф", "he": "יוסף"},
    },
    "yosef": {
        "origin": "Hebrew",
        "meaning": "He will add. English: Joseph.",
        "forms": {"ru": "Йосеф", "he": "יוסף"},
    },
    "benjamin": {
        "origin": "Hebrew",
        "meaning": "Son of the right hand / son of the south.",
        "forms": {"ru": "Бенджамин", "he": "בנימין"},
    },
    "samuel": {
        "origin": "Hebrew",
        "meaning": "God has heard. Hebrew: Shmuel.",
        "forms": {"ru": "Сэмюэл", "he": "שמואל"},
    },
    "eden": {
        "origin": "Hebrew",
        "meaning": "Delight / paradise.",
        "forms": {"ru": "Эден", "he": "עדן"},
    },
    "aria": {
        "origin": "Italian / Hebrew (homonym)",
        "meaning": "Air / melody (Italian); lioness (Hebrew Ariel root, popular use).",
        "forms": {"ru": "Ария", "he": "אריה"},
    },
    "leo": {
        "origin": "Latin",
        "meaning": "Lion.",
        "forms": {"ru": "Лео", "he": "ליאו"},
    },
    "leon": {
        "origin": "Greek / Latin",
        "meaning": "Lion.",
        "forms": {"ru": "Леон", "he": "ליאון"},
    },
    "maya": {
        "origin": "Multiple",
        "meaning": "Illusion (Sanskrit); water (Hebrew popular use); Roman goddess.",
        "forms": {"ru": "Майя", "he": "מאיה"},
    },
    "ava": {
        "origin": "Latin / Germanic",
        "meaning": "Life / bird — modern popular form.",
        "forms": {"ru": "Ава", "he": "אווה"},
    },
    "zoe": {
        "origin": "Greek",
        "meaning": "Life.",
        "forms": {"ru": "Зои", "he": "זואי"},
    },
    "zoey": {
        "origin": "Greek",
        "meaning": "Life.",
        "forms": {"ru": "Зои", "he": "זואי"},
    },
    "zoya": {
        "origin": "Greek (via Slavic)",
        "meaning": "Life.",
        "forms": {"ru": "Зоя", "he": "זויה"},
    },
    "susan": {
        "origin": "Hebrew (via Persian lily)",
        "meaning": "Lily. Related: Shoshana.",
        "forms": {"ru": "Сьюзан", "he": "סוזן"},
    },
    "shoshana": {
        "origin": "Hebrew",
        "meaning": "Lily / rose. English: Susan / Susanna.",
        "forms": {"ru": "Шошана", "he": "שושנה"},
    },
    "victoria": {
        "origin": "Latin",
        "meaning": "Victory.",
        "forms": {"ru": "Виктория", "he": "ויקטוריה"},
    },
    # --- Family-board / Z-cluster ---
    "zina": {
        "origin": "Russian / Arabic / Greek",
        "meaning": (
            "Russian short form of Zinaida (Greek Zenais — of Zeus). "
            "Also Arabic زينة (zīna) — ornament / beauty. Spelling variant: Zena."
        ),
        "forms": {"ru": "Зина", "he": "זינה"},
        "pron_en": "ZEE-nuh",
    },
    "zena": {
        "origin": "Russian / Arabic / Greek",
        "meaning": (
            "Spelling of Zina. Russian short form of Zinaida (of Zeus). "
            "Also Arabic زينة — ornament / beauty."
        ),
        "forms": {"ru": "Зина", "he": "זינה"},
        "pron_en": "ZEE-nuh",
    },
    "zinaida": {
        "origin": "Russian (from Greek)",
        "meaning": "Of Zeus (Zenais). Diminutive: Zina / Zena.",
        "forms": {"ru": "Зинаида", "he": "זינאידה"},
        "pron_en": "zee-NY-duh",
    },
    "ziana": {
        "origin": "Arabic / modern multicultural",
        "meaning": (
            "Often linked to Arabic roots for light / splendour or ornament / beauty. "
            "Modern form; near Zina / Zena."
        ),
        "forms": {"ru": "Зиана", "he": "זיאנה"},
        "pron_en": "zee-AH-nuh",
    },
    "zelda": {
        "origin": "Germanic / Yiddish",
        "meaning": (
            "Short for Griselda (Old High German: gray battle-maid). "
            "In Yiddish also associated with blessed / happy."
        ),
        "forms": {"ru": "Зельда", "he": "זלדה"},
        "pron_en": "ZEL-duh",
    },
    "orly": {
        "origin": "Hebrew",
        "meaning": "My light (אור + לי). Modern Israeli name.",
        "forms": {"ru": "Орли", "he": "אורלי"},
        "pron_en": "OR-lee",
    },
    "ettel": {
        "origin": "Yiddish (Ashkenazi)",
        "meaning": (
            "Traditional Ashkenazi given name. Usually linked to Germanic Ethel "
            "(noble) and/or used alongside Esther; Yiddish עטל / עתל. Variant: Etel."
        ),
        "forms": {"ru": "Этель", "he": "עטל"},
        "pron_en": "Etel",
    },
    "etel": {
        "origin": "Yiddish (Ashkenazi)",
        "meaning": (
            "Same cluster as Ettel — Yiddish form often tied to Ethel (noble) "
            "and/or Esther. Variant: Ettel."
        ),
        "forms": {"ru": "Этель", "he": "עתל"},
        "pron_en": "Etel",
    },
    "ester": {
        "origin": "Hebrew / Persian (via Bible)",
        "meaning": (
            "Biblical queen Esther (אסתר). Often linked to Persian “star”; "
            "Hebrew spelling Ester. Nickname: Eti."
        ),
        "forms": {"ru": "Эстер", "he": "אסתר"},
        "pron_en": "Ester",
    },
    "esther": {
        "origin": "Hebrew / Persian (via Bible)",
        "meaning": (
            "Biblical queen Esther (אסתר). Often linked to Persian “star”. "
            "Hebrew: Ester. Nickname: Eti."
        ),
        "forms": {"ru": "Эстер", "he": "אסתר"},
        "pron_en": "Esther",
    },
    "suzy": {
        "origin": "Hebrew (via Susan / Susannah)",
        "meaning": "Diminutive of Susan/Susannah from Shoshana — lily.",
        "forms": {"ru": "Сьюзи", "he": "סוזי"},
        "pron_en": "SOO-zee",
    },
    "susie": {
        "origin": "Hebrew (via Susan / Susannah)",
        "meaning": "Diminutive of Susan/Susannah from Shoshana — lily.",
        "forms": {"ru": "Сьюзи", "he": "סוזי"},
        "pron_en": "SOO-zee",
    },
    "hazel": {
        "origin": "English",
        "meaning": "Hazel tree; also the eye color. Nature name.",
        "forms": {"ru": "Хейзел", "he": "הייזל"},
        "pron_en": "HAY-zuhl",
    },
    "zack": {
        "origin": "Hebrew (via Zachary / Isaac)",
        "meaning": "Short for Zachary (God remembers) or linked to Isaac / Yitzhak.",
        "forms": {"ru": "Зак", "he": "זאק"},
        "pron_en": "Zack",
    },
    "zara": {
        "origin": "Arabic / Hebrew",
        "meaning": "Blooming flower / princess. Related: Zahra, Sarah.",
        "forms": {"ru": "Зара", "he": "זארה"},
        "pron_en": "ZAHR-uh",
    },
    "izabella": {
        "origin": "Hebrew (via Spanish Isabel / Isabella)",
        "meaning": "God is my oath / pledged to God. Variant of Isabella.",
        "forms": {"ru": "Изабелла", "he": "איזבלה"},
        "pron_en": "iz-uh-BEL-uh",
    },
    "isabella": {
        "origin": "Hebrew (via Spanish Isabel)",
        "meaning": "God is my oath / pledged to God. Related: Isabel, Izabella.",
        "forms": {"ru": "Изабелла", "he": "איזבלה"},
        "pron_en": "iz-uh-BEL-uh",
    },
}

_ORIGIN_I18N: dict[str, dict[str, str]] = {
    "hebrew": {"en": "Hebrew", "ru": "иврит", "he": "עברית"},
    "greek": {"en": "Greek", "ru": "греческое", "he": "יוונית"},
    "latin": {"en": "Latin", "ru": "латинское", "he": "לטינית"},
    "french": {"en": "French", "ru": "французское", "he": "צרפתית"},
    "germanic": {"en": "Germanic", "ru": "германское", "he": "גרמאנית"},
    "irish": {"en": "Irish", "ru": "ирландское", "he": "אירית"},
    "arabic": {"en": "Arabic", "ru": "арабское", "he": "ערבית"},
    "russian": {"en": "Russian / Slavic", "ru": "русское / славянское", "he": "רוסית / סלאבית"},
    "slavic": {"en": "Slavic", "ru": "славянское", "he": "סלאבית"},
    "persian": {"en": "Persian", "ru": "персидское", "he": "פרסית"},
    "sanskrit": {"en": "Sanskrit", "ru": "санскрит", "he": "סנסקריט"},
    "italian": {"en": "Italian", "ru": "итальянское", "he": "איטלקית"},
    "yiddish": {"en": "Yiddish (Ashkenazi)", "ru": "идиш (ашкеназское)", "he": "יידיש (אשכנזי)"},
    "english": {"en": "English", "ru": "английское", "he": "אנגלית"},
}

_REGION_ORIGIN: dict[str, str] = {
    "he": "Hebrew",
    "ru": "Russian / Slavic",
    "ar": "Arabic",
    "en": "English-speaking use",
    "fr": "French",
    "de": "Germanic",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "pl": "Polish / Slavic",
    "hi": "Indian (Hindi sphere)",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "tr": "Turkish",
    "nl": "Dutch",
    "sv": "Swedish",
    "no": "Norwegian",
    "da": "Danish",
    "fi": "Finnish",
}

_LANGS = ("en", "ru", "he")


def _localize_origin(origin: str, lang: str) -> str:
    raw = (origin or "").strip()
    if not raw:
        return ""
    if lang == "en":
        return raw
    key = raw.casefold()
    if key in _ORIGIN_I18N:
        return _ORIGIN_I18N[key][lang]
    # Simple single-label origins only (Hebrew, Latin, …) — keep compounds in English
    if "/" in raw or "·" in raw:
        return raw
    first = key.split("(")[0].strip().split()[0] if key else ""
    mapped = _ORIGIN_I18N.get(first)
    if mapped:
        return mapped.get(lang) or raw
    return raw


def _lookup_keys(spelling: str) -> list[str]:
    """Casefold keys to try, including slash/comma alternatives (Ettel / Etel)."""
    import re

    s = (spelling or "").strip()
    if not s:
        return []
    parts = [p.strip() for p in re.split(r"[/,|]+", s) if p.strip()]
    keys: list[str] = []
    for p in [s, *parts]:
        cf = p.casefold()
        if cf not in keys:
            keys.append(cf)
    return keys


def _corpus_regions(spelling: str) -> list[str]:
    from stork.names_corpus import regions_for_spelling

    for key in _lookup_keys(spelling):
        regs = regions_for_spelling(key)
        if regs:
            return regs
    return []


def _origin_from_regions(regions: list[str]) -> str:
    if not regions:
        return ""
    # Prefer culturally specific over broad "en"
    priority = ("he", "ru", "ar", "hi", "ja", "ko", "zh", "fr", "de", "es", "it", "pl", "tr", "en")
    ordered = sorted(regions, key=lambda r: priority.index(r) if r in priority else 99)
    labels: list[str] = []
    seen: set[str] = set()
    for r in ordered[:2]:
        label = _REGION_ORIGIN.get(r)
        if label and label not in seen:
            seen.add(label)
            labels.append(label)
    return " · ".join(labels)


def _empty_locales() -> dict[str, dict[str, str]]:
    return {lang: {"pronunciation": "", "origin": "", "meaning": ""} for lang in _LANGS}


def lookup_name_meta(spelling: str) -> dict[str, Any]:
    """Return autofill hints for a spelling (nicknames, locales, corpus flags)."""
    spelling = (spelling or "").strip()
    keys = _lookup_keys(spelling)
    regions = _corpus_regions(spelling) if spelling else []
    curated = None
    for key in keys:
        curated = _ETYMOLOGY.get(key)
        if curated:
            break
    # Nicknames from primary token when slash form
    nick_source = keys[1] if len(keys) > 1 else (keys[0] if keys else "")
    nicks = suggest_nicknames(nick_source) if nick_source else []
    locales = _empty_locales()

    origin_en = ""
    meaning_en = ""
    forms: dict[str, str] = {}
    pron_en = ""
    source = "none"

    if curated:
        source = "curated"
        origin_en = str(curated.get("origin") or "").strip()
        meaning_en = str(curated.get("meaning") or "").strip()
        pron_en = str(curated.get("pron_en") or "").strip()
        forms = {k: str(v).strip() for k, v in (curated.get("forms") or {}).items() if str(v).strip()}
    elif regions:
        source = "corpus"
        origin_en = _origin_from_regions(regions)

    if spelling:
        if pron_en:
            locales["en"]["pronunciation"] = pron_en
        else:
            locales["en"]["pronunciation"] = (
                spelling if "/" not in spelling else (keys[1].title() if len(keys) > 1 else spelling)
            )
        locales["en"]["origin"] = _localize_origin(origin_en, "en") if origin_en else ""
        locales["en"]["meaning"] = meaning_en
        for lang in ("ru", "he"):
            locales[lang]["pronunciation"] = forms.get(lang, "")
            locales[lang]["origin"] = _localize_origin(origin_en, lang) if origin_en else ""
            locales[lang]["meaning"] = meaning_en

    return {
        "spelling": spelling,
        "known": bool(curated or regions),
        "in_corpus": bool(regions),
        "regions": regions,
        "source": source,
        "nicknames": nicks,
        "nicknames_text": format_nicknames(nicks),
        "locales": locales,
        "origin": locales["en"]["origin"],
        "meaning": meaning_en,
        "form_ru": locales["ru"]["pronunciation"],
        "form_he": locales["he"]["pronunciation"],
    }


def merge_locales_with_meta(
    spelling: str,
    locales: dict[str, Any] | None,
) -> dict[str, dict[str, str]]:
    """Fill empty locale fields from lookup; never overwrite user-provided text."""
    meta = lookup_name_meta(spelling)
    base = _empty_locales()
    incoming = locales or {}
    for lang in _LANGS:
        raw = incoming.get(lang) or {}
        if not isinstance(raw, dict):
            raw = {}
        hint = meta["locales"].get(lang) or {}
        out: dict[str, str] = {}
        for field in ("pronunciation", "origin", "meaning"):
            user_val = str(raw.get(field) or "").strip()
            hint_val = str(hint.get(field) or "").strip()
            out[field] = (user_val or hint_val)[:500 if field == "meaning" else 200]
        # English spoken form defaults to spelling
        if lang == "en" and not out["pronunciation"]:
            out["pronunciation"] = spelling.strip()[:200]
        base[lang] = out
    return base


def apply_flat_overrides(
    locales: dict[str, dict[str, str]],
    *,
    origin: str = "",
    meaning: str = "",
    form_ru: str = "",
    form_he: str = "",
) -> dict[str, dict[str, str]]:
    """Apply simplified-form fields across languages (origin/meaning shared)."""
    origin = (origin or "").strip()
    meaning = (meaning or "").strip()
    form_ru = (form_ru or "").strip()
    form_he = (form_he or "").strip()
    out = {lang: dict(payload) for lang, payload in locales.items()}
    if origin:
        for lang in _LANGS:
            out[lang]["origin"] = _localize_origin(origin, lang)[:200]
            # If user typed a freeform origin, keep EN as-is for en
            if lang == "en":
                out[lang]["origin"] = origin[:200]
    if meaning:
        for lang in _LANGS:
            out[lang]["meaning"] = meaning[:500]
    if form_ru:
        out["ru"]["pronunciation"] = form_ru[:200]
    if form_he:
        out["he"]["pronunciation"] = form_he[:200]
    return out
