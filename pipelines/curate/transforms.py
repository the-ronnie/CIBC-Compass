"""Transform vocabulary for config/field_mapping.yaml.

Each transform turns one raw column into standard identity field(s) as a DuckDB SQL
expression. The same expressions produce the L1-03 verification evidence and build the
curated tables in L1-04, so what was reviewed is exactly what runs.
"""

from __future__ import annotations

import re

STANDARD_FIELDS = {
    "source_customer_key": "the system's own customer key (CRM ID, card ref, borrower ref, CIF, bureau subject ref)",
    "linked_customer_key": "key of ANOTHER person on the same product (joint holder, co-borrower) — link, never merge",
    "duplicate_of_key": "key of the record this one is a known duplicate of",
    "given_name": "first / given name, upper case, accents stripped",
    "middle_name": "middle name or initial, upper case",
    "family_name": "last / family name, upper case, accents stripped",
    "person_name": "a single raw name string to split into given / middle / family / initial (use with name_parse)",
    "date_of_birth": "DATE",
    "phone_e164": "primary phone as +1XXXXXXXXXX",
    "alt_phone_e164": "secondary / work phone as +1XXXXXXXXXX",
    "phone_pattern": "phone as a SQL LIKE pattern; masked digits become _ (e.g. +1416555___12)",
    "email": "lower case",
    "address_line": "street address",
    "city": "municipality",
    "province_code": "2-letter province",
    "postal_code": "Canadian postal code as 'A1A 1A1'",
    "national_id_hash": "hashed national ID (already hashed at source)",
    "ignore": "not used for identity (e.g. a raw duplicate of a cleaner column in the same table)",
}

NAME_PATTERNS = {
    "first_middle_last": "'GIVEN [MIDDLE] FAMILY'; a value containing a comma is read as 'FAMILY, GIVEN [MIDDLE]'",
    "last_comma_first": "'FAMILY, GIVEN [MIDDLE]'",
    "last_then_initials": "'FAMILY G [M]' — family name followed by initials only",
    "initial_or_first_then_last": "'G. FAMILY' or 'GIVEN FAMILY' or 'FAMILY/GIVEN' (slash, no space) or just 'FAMILY'",
    "upper_is_last_first": "all-caps values are 'FAMILY GIVEN', other values are 'GIVEN [MIDDLE] FAMILY'",
}

TRANSFORMS = {
    "as_is": "trimmed, empty string -> NULL",
    "trim_upper": "trimmed, upper case",
    "trim_lower": "trimmed, lower case",
    "name_upper": "trimmed, upper case, accents and dots removed (for single-name columns)",
    "lpad": "left-pad with a character to a fixed width; params: {width: int, char: str}",
    "parse_date": "parse text to DATE trying formats in order; params: {formats: [strptime formats]}",
    "phone_to_e164": "strip punctuation and extensions; 10 digits -> +1 prefix; 11 digits starting 1 -> + prefix",
    "phone_masked_pattern": "like phone_to_e164, but masked digits (x) become _ so it can be used with LIKE",
    "postal_normalise": "upper case, 'A1A 1A1'; invalid -> NULL",
    "postal_from_address_tail": "extract a postal code at the end of a one-line address, then postal_normalise",
    "name_parse": "split a full-name string; params: {pattern: one of NAME_PATTERNS}",
    "ignore": "column not used",
}

_FMT = re.compile(r"^[%A-Za-z/\-. :]+$")


def _clean(col: str) -> str:
    return f"nullif(trim({col}), '')"


def _norm_name(expr: str) -> str:
    return f"nullif(upper(strip_accents(trim(regexp_replace({expr}, '[.]', '', 'g')))), '')"


def _phone_digits(col: str) -> str:
    no_ext = f"regexp_replace({_clean(col)}, '\\s+(x|ext\\.?)\\s*[0-9]+$', '', 'i')"
    return f"regexp_replace({no_ext}, '[^0-9]', '', 'g')"


def _e164(digits: str) -> str:
    return (
        f"CASE WHEN length({digits}) = 10 AND left({digits}, 1) NOT IN ('0', '1') THEN '+1' || {digits} "
        f"WHEN length({digits}) = 11 AND left({digits}, 1) = '1' THEN '+' || {digits} END"
    )


def _postal(expr: str) -> str:
    p = f"upper(regexp_replace({expr}, '[^A-Za-z0-9]', '', 'g'))"
    return f"CASE WHEN regexp_full_match({p}, '[A-Z][0-9][A-Z][0-9][A-Z][0-9]') THEN left({p}, 3) || ' ' || right({p}, 3) END"


def _name_parse(col: str, pattern: str) -> dict[str, str]:
    n = f"upper(strip_accents(trim(regexp_replace(regexp_replace({col}, '[.]', '', 'g'), '\\s+', ' ', 'g'))))"
    toks = f"string_split({n}, ' ')"
    n_tok = f"len({toks})"

    comma_family = f"nullif(trim(split_part({n}, ',', 1)), '')"
    rest = f"string_split(trim(split_part({n}, ',', 2)), ' ')"
    comma = {
        "given_name": f"nullif({rest}[1], '')",
        "middle_name": f"CASE WHEN len({rest}) >= 2 THEN {rest}[2] END",
        "family_name": comma_family,
    }
    fml = {
        "given_name": f"{toks}[1]",
        "middle_name": f"CASE WHEN {n_tok} >= 3 THEN {toks}[2] END",
        "family_name": f"CASE WHEN {n_tok} >= 2 THEN {toks}[-1] END",
    }

    if pattern == "last_comma_first":
        out = comma
    elif pattern == "first_middle_last":
        has_comma = f"contains({n}, ',')"
        out = {k: f"CASE WHEN {has_comma} THEN {comma[k]} ELSE {fml[k]} END" for k in fml}
    elif pattern == "last_then_initials":
        words = f"list_filter({toks}, t -> length(t) > 1)"
        inits = f"list_filter({toks}, t -> length(t) = 1)"
        out = {
            "given_name": "NULL::VARCHAR",
            "middle_name": f"{inits}[2]",
            "family_name": f"nullif(array_to_string({words}, ' '), '')",
            "given_initial": f"{inits}[1]",
        }
    elif pattern == "initial_or_first_then_last":
        slash = f"contains({n}, '/')"
        slash_given = f"nullif(trim(split_part({n}, '/', 2)), '')"
        single = f"{n_tok} = 1"
        first_is_initial = f"length({toks}[1]) = 1"
        out = {
            "given_name": f"CASE WHEN {slash} THEN {slash_given} "
                          f"WHEN {single} OR {first_is_initial} THEN NULL ELSE {toks}[1] END",
            "middle_name": f"CASE WHEN NOT {slash} AND {n_tok} >= 3 THEN {toks}[2] END",
            "family_name": f"CASE WHEN {slash} THEN nullif(trim(split_part({n}, '/', 1)), '') ELSE {toks}[-1] END",
            "given_initial": f"CASE WHEN {slash} THEN left({slash_given}, 1) "
                             f"WHEN {single} THEN NULL ELSE left({toks}[1], 1) END",
        }
    elif pattern == "upper_is_last_first":
        is_upper = f"trim({col}) = upper(trim({col}))"
        lf = {
            "given_name": f"CASE WHEN {n_tok} >= 2 THEN {toks}[2] END",
            "middle_name": f"CASE WHEN {n_tok} >= 3 THEN {toks}[3] END",
            "family_name": f"{toks}[1]",
        }
        out = {k: f"CASE WHEN {is_upper} THEN {lf[k]} ELSE {fml[k]} END" for k in fml}
    else:
        raise ValueError(f"unknown name_parse pattern {pattern!r}; expected one of {sorted(NAME_PATTERNS)}")

    out.setdefault("given_initial", f"left({out['given_name']}, 1)")
    return {k: f"nullif({v}, '')" for k, v in out.items()}


def expressions(column: str, standard_field: str, transform: str, params: dict | None = None) -> dict[str, str]:
    """SQL expression(s) for one mapping line, keyed by the standard field(s) produced."""
    params = params or {}
    col = '"' + column.replace('"', '""') + '"'

    if transform == "ignore" or standard_field == "ignore":
        return {}
    if transform == "name_parse":
        return _name_parse(col, params.get("pattern", ""))
    if transform == "as_is":
        expr = _clean(col)
    elif transform == "trim_upper":
        expr = f"upper({_clean(col)})"
    elif transform == "trim_lower":
        expr = f"lower({_clean(col)})"
    elif transform == "name_upper":
        expr = _norm_name(col)
    elif transform == "lpad":
        width, char = int(params.get("width", 10)), str(params.get("char", "0"))
        if len(char) != 1 or char == "'":
            raise ValueError(f"lpad char must be one character, got {char!r}")
        expr = f"lpad({_clean(col)}, {width}, '{char}')"
    elif transform == "parse_date":
        fmts = params.get("formats") or []
        if not fmts or not all(_FMT.match(f) for f in fmts):
            raise ValueError(f"parse_date needs a list of strptime formats, got {fmts!r}")
        expr = "coalesce(" + ", ".join(f"try_strptime({_clean(col)}, '{f}')::DATE" for f in fmts) + ")"
    elif transform == "phone_to_e164":
        expr = _e164(_phone_digits(col))
    elif transform == "phone_masked_pattern":
        # Card system masks digits 7-8 with a fixed 'xxx' (e.g. 587440xxx35 = +1 587 440 09 35),
        # so the mask length says nothing about how many digits are hidden.
        masked = f"regexp_replace({_clean(col)}, '[^0-9xX]', '', 'g')"
        expr = (
            f"CASE WHEN regexp_full_match({masked}, '[0-9]{{6}}[xX]+[0-9]{{2}}') "
            f"THEN '+1' || left({masked}, 6) || '__' || right({masked}, 2) "
            f"ELSE {_e164(_phone_digits(col))} END"
        )
    elif transform == "postal_normalise":
        expr = _postal(_clean(col))
    elif transform == "postal_from_address_tail":
        tail = f"regexp_extract({_clean(col)}, '([A-Za-z][0-9][A-Za-z] ?[0-9][A-Za-z][0-9])\\s*$', 1)"
        expr = _postal(tail)
    else:
        raise ValueError(f"unknown transform {transform!r}; expected one of {sorted(TRANSFORMS)}")

    target = "family_name" if standard_field == "person_name" else standard_field
    return {target: expr}
