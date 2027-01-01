"""Contract documents (#239): what a project is built to, and the citations
that follow from it.

A spec declares them in its `contract_documents:` block:

    contract_documents:
      pack: caltrans/2025          # an agency's edition, as data
      standard_plans: ...          # optional: one at a time, over the pack's
      standard_specifications: ...
      special_provisions: {document: <name>}
      plans: {document: <name>}    # the project plan set

`pack`, `standard_plans` and `standard_specifications` each name a pack:
`<agency>/<edition>`, read from `contract_documents/<edition>.yaml` in the
agency's package (the registry's TABLE_PACKS), or a pack file by path
(relative to the spec). `standard_plans` and `standard_specifications` may
also be given inline, in a pack's own shape. A pack is

    agency: <name>
    edition: "<edition>"
    source: <where the documents are published>
    standard_plans:
      document: <the document's Identification>
      family_document: <how a family dictionary class names a sheet's plan>
      sheets: [<every sheet of the edition>]
    standard_specifications:
      document: <the document's Identification>

so adding an agency is data, not code.

Step 1 cites standard plans: an element whose family dictionary class fixes
a standard plan sheet S (its `Pset_*Common.Reference`) cites S of the
declared standard plans, with the basis "family class <code>", only when
the class names that plan as "<family_document> S" (the agency agrees) and
the edition lists S. A class with no Reference fixes the sheet its
DocumentReference names as "<family_document> S" (the B11-51 handrail's
parts), and the edition must list it too. A class that fixes no sheet cites
nothing; one that names another agency's plan, or a sheet the edition does
not list, cites nothing and is warned of, by class and sheet. Nothing is
guessed.
"""
from __future__ import annotations

import re
from pathlib import Path

#: the keys a spec's contract_documents: block may carry
KEYS = ("pack", "standard_plans", "standard_specifications",
        "special_provisions", "plans")

#: a dictionary property set that fixes a class's standard plan sheet
COMMON = re.compile(r"^Pset_\w+Common$")


def _pack_file(ref: str, base: Path | None):
    """Where the pack `ref` is: a file by path, or `<agency>/<edition>`."""
    if ref.lower().endswith((".yaml", ".yml")):
        p = Path(ref)
        return p if p.is_absolute() or base is None else base / p
    agency, _, edition = ref.partition("/")
    from bimforge.author.families.registry import TABLE_PACKS
    if agency not in TABLE_PACKS or not edition or "/" in edition:
        raise ValueError(f"pack {ref!r} must be <agency>/<edition> or a "
                         f"pack file; agencies: {', '.join(sorted(TABLE_PACKS))}")
    from importlib.resources import files
    f = files(TABLE_PACKS[agency]) / "contract_documents" / f"{edition}.yaml"
    if not f.is_file():
        raise ValueError(f"pack {ref!r}: {agency} has no {edition} "
                         f"contract documents")
    return f


def load_pack(ref, base: Path | None = None) -> dict:
    """The pack `ref` names, read."""
    import yaml
    f = _pack_file(str(ref), base)
    try:
        data = yaml.safe_load(f.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"pack {ref!r}: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError(f"pack {ref!r} is not a mapping")
    return data


def _text(v, where: str) -> str:
    if isinstance(v, bool) or v is None or not str(v).strip():
        raise ValueError(f"{where}: must be text")
    return str(v).strip()


def _plans(data, where: str) -> dict:
    """A standard_plans section, checked: {document, family_document,
    sheets (a set)}."""
    if not isinstance(data, dict):
        raise ValueError(f"{where}: must be a mapping {{document, "
                         f"family_document, sheets}}")
    unknown = sorted(set(data) - {"document", "family_document", "sheets"})
    if unknown:
        raise ValueError(f"{where}: unknown keys {unknown}")
    sheets = data.get("sheets")
    if not isinstance(sheets, list) or not sheets:
        raise ValueError(f"{where}.sheets: must list the edition's sheets")
    return {"document": _text(data.get("document"), f"{where}.document"),
            "family_document": _text(data.get("family_document"),
                                     f"{where}.family_document"),
            "sheets": frozenset(_text(s, f"{where}.sheets") for s in sheets)}


def _specs(data, where: str) -> dict:
    if not isinstance(data, dict) or set(data) != {"document"}:
        raise ValueError(f"{where}: must be {{document}}")
    return {"document": _text(data["document"], f"{where}.document")}


def _named(data, where: str) -> dict:
    """special_provisions: or plans: {document}."""
    if not isinstance(data, dict) or set(data) != {"document"}:
        raise ValueError(f"{where}: must be {{document: <name>}}")
    return {"document": _text(data["document"], f"{where}.document")}


def _section(value, key: str, where: str, base, read) -> dict:
    """`key` given inline (value is it) or of the pack value names."""
    if isinstance(value, dict):
        return read(value, f"{where}.{key}")
    ref = _text(value, f"{where}.{key}")
    try:
        pack = load_pack(ref, base)
    except ValueError as exc:
        raise ValueError(f"{where}.{key}: {exc}") from None
    if pack.get(key) is None:
        raise ValueError(f"{where}.{key}: pack {ref!r} declares no {key}")
    return read(pack[key], f"pack {ref}: {key}")


def parse(data, where: str = "contract_documents",
          base: Path | None = None) -> dict:
    """A spec's `contract_documents:` block, checked and resolved:
    {standard_plans, standard_specifications, special_provisions, plans},
    each a section or None. `base` is the directory a pack file is read
    relative to (the spec's)."""
    if data is None:
        return dict.fromkeys(KEYS[1:])
    if not isinstance(data, dict):
        raise ValueError(f"{where}: must be a mapping ({', '.join(KEYS)})")
    unknown = sorted(set(data) - set(KEYS))
    if unknown:
        raise ValueError(f"{where}: unknown keys {unknown} (it takes "
                         f"{', '.join(KEYS)})")
    pack = ref = None
    if data.get("pack") is not None:
        ref = _text(data["pack"], f"{where}.pack")
        try:
            pack = load_pack(ref, base)
        except ValueError as exc:
            raise ValueError(f"{where}.pack: {exc}") from None
    out = {}
    for key, read in (("standard_plans", _plans),
                      ("standard_specifications", _specs)):
        if key in data:              # over the pack's; null declares none
            out[key] = (None if data[key] is None
                        else _section(data[key], key, where, base, read))
        elif pack is not None and pack.get(key) is not None:
            out[key] = read(pack[key], f"pack {ref}: {key}")
        else:
            out[key] = None
    for key in ("special_provisions", "plans"):
        out[key] = (_named(data[key], f"{where}.{key}")
                    if data.get(key) is not None else None)
    return out


# ----------------------------------------------------------------- cite
def class_sheets(code: str) -> list[str]:
    """The standard plan sheets a family dictionary class fixes, as its
    Pset_*Common.Reference."""
    from bimforge.author import family_dictionary as fd
    return sorted({props["Reference"]
                   for pset, props in fd.reference_psets(code).items()
                   if COMMON.match(pset) and "Reference" in props})


def plan_sheets(code: str, named: str, family_document: str) -> list[str]:
    """The standard plan sheets the class `code` fixes: its Reference
    (class_sheets), or, without one, the sheet its DocumentReference `named`
    names as "<family_document> S". [] when it fixes none."""
    sheets = class_sheets(code)
    if sheets:
        return sheets
    m = re.fullmatch(re.escape(family_document) + r" (\S+)", named)
    return [m.group(1)] if m else []


def standard_plan_citations(model, plans: dict | None, log=None) -> int:
    """Cite, on every element of `model`, the standard plan sheet its
    family class fixes, of `plans` (a parsed standard_plans section; None
    cites nothing), by plan_sheets. Each citation's basis is "family class
    <code>". A class naming another plan, or a sheet `plans` does not list,
    is warned of once per (class, sheet) and cites nothing. Returns how
    many were added."""
    if plans is None:
        return 0
    from bimforge.author import family_dictionary as fd
    from bimforge.bim.documents import parse_entry
    warn: dict = {}          # (class, sheet, why) -> elements
    n = 0
    for el in model.elements:
        code = el.family_class
        if not code or not fd.has_class(code):
            continue
        named = fd.classes()[code].get("DocumentReference") or ""
        for sheet in plan_sheets(code, named, plans["family_document"]):
            if named != f"{plans['family_document']} {sheet}":
                why = (f"names its plan as {named!r}, not "
                       f"'{plans['family_document']} {sheet}'")
            elif sheet not in plans["sheets"]:
                why = f"{plans['document']} has no sheet {sheet}"
            else:
                cite = parse_entry({"document": plans["document"],
                                    "identification": sheet,
                                    "basis": f"family class {code}"},
                                   el.name)
                have = [parse_entry(d, el.name) for d in el.documents]
                if cite not in have:
                    el.documents.append(cite)
                    n += 1
                continue
            warn.setdefault((code, sheet, why), []).append(el.name)
    for (code, sheet, why), names in sorted(warn.items()):
        (log or print)(f"warning: family class {code} fixes standard plan "
                       f"sheet {sheet} but {why}: not cited on "
                       f"{len(names)} element(s)")
    return n


def cite(model, declared: dict, log=None) -> int:
    """Every automatic citation the declared contract documents give
    (#239 step 1: the standard plans). Returns how many were added."""
    return standard_plan_citations(model, declared.get("standard_plans"),
                                   log)


# --------------------------------------------------------------- report
def element_citations(element) -> list[dict]:
    """What an IFC element cites: {document, identification (the sheet,
    or the file), detail, basis}, in documents.read's order."""
    from bimforge.bim.documents import read
    return [{"document": c["document"],
             "identification": c["identification"] or c["location"],
             "detail": c["detail"], "basis": c["basis"]}
            for c in read(element)]


def citations(f) -> list[dict]:
    """Every citation in the IFC `f`, one row per (product, citation), an
    alignment's source file too:
    {element, global_id, ifc_class, document, identification, detail,
    basis}, sorted by element then document and sheet."""
    rows = [{"element": el.Name, "global_id": el.GlobalId,
             "ifc_class": el.is_a(), **c}
            for el in f.by_type("IfcProduct") for c in element_citations(el)]
    return sorted(rows, key=lambda r: tuple(str(r[k] or "") for k in (
        "element", "global_id", "document", "identification", "detail",
        "basis")))
