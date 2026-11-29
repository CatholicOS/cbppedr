"""Check the catalogs against the repository's rules.

- identifiers: bpers:/bplace:/bevent: matching their catalog, lowercase ASCII slug,
  optional "." discriminator, unique across catalogs;
- every relation target exists; every attested unit exists in CBTUDR;
- descriptions at most 30 words and 220 characters per language (our own words, never source text);
- names: Italian and English present;
- evidence: at least one location, each a dictionary sense (ndeib:), the Herodian tree
  (bj:herodian-tree), a Jerusalem Bible note or introduction (bj:note:, bj:intro:), a Nova Vulgata verse
  (nv:<CBTUDR unit>, an existing unit), a reviewer's round (reviewer:round2) or a publication listed in
  data/curated/sources.json (pub:<key>#<locator>);
- labels: each on an attested unit, `as` name or designation, editions from the known list,
  each label at most six words;
- conjectures: a known relation and target, a status, opinions with a source from
  data/curated/sources.json, a well-formed locator, a stance and a short summary;
- data/unnamed.json (persons no edition names): anon: keys, units and nv: evidence that exist,
  a tie to an existing entry;
- kinds from the schema's list for the type; relations from the schema's vocabulary, with a
  target of the type the relation needs; Wikidata items well formed and held by one entry only.

Usage: python validate.py   (exit 1 if there are problems)
"""

from __future__ import annotations

import json
import re
import sys
from functools import cache
from pathlib import Path

from build_catalog import SOURCE_KIND, SOURCE_TYPE, TARGET_TYPE
from units import CBTUDR

ROOT = Path(__file__).resolve().parent.parent
PREFIX = {"persons": "bpers", "places": "bplace", "events": "bevent"}
TYPE = {"persons": "person", "places": "place", "events": "event"}
KINDS = {"person": {"individual", "group", "deity", "extra-biblical", "other"},
         "place": {"city", "region", "mountain", "river", "sea", "valley", "desert", "site", "building", "other"},
         "event": {"episode", "battle", "assembly", "other"}}
QID = re.compile(r"^Q[1-9][0-9]*$")
EVIDENCE = re.compile(r"^(ndeib:.+|bj:herodian-tree|bj:(note:[0-9]?[A-Za-z]+\.[^#\s]+|intro:[A-Za-z0-9-]+)(#p\d+)?|nv:btu:\S+)$")
EDITIONS = {"NVBSE", "VGCL", "CEI2008", "NABRE", "DRB"}
MAX_DESCRIPTION_WORDS, MAX_DESCRIPTION_CHARS = 30, 220
ID = re.compile(r"^(bpers|bplace|bevent):[a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)?$")


@cache
def _units() -> frozenset[str]:
    out = set()
    for f in (CBTUDR / "data/units").glob("*.json"):
        out.update(u["id"] for u in json.loads(f.read_text(encoding="utf-8"))["units"])
    return frozenset(out)


def _evidence_ok(ev: str, sources: dict[str, dict] | None) -> bool:
    """A location (ndeib:, bj:, nv:), or a reviewer's round (reviewer:round2) or a publication listed in
    sources.json with its authority (pub:catechismus-1997#391): a reviewed identification's sources.
    Without `sources`, a publication is checked for its form only."""
    if EVIDENCE.match(ev) or LOCATOR["reviewer"].match(ev) or re.fullmatch(r"jev:[a-z0-9.-]+", ev):
        return True
    if not LOCATOR["pub"].match(ev):
        return False
    return sources is None or ev.split("#")[0] in sources


def problems(catalogs: dict[str, dict], sources: dict[str, dict] | None = None) -> list[str]:
    out: list[str] = []
    seen: dict[str, str] = {}
    for name, cat in catalogs.items():
        for eid in cat["entries"]:
            if eid in seen:
                out.append(f"{eid}: in both {seen[eid]} and {name}")
            seen[eid] = name
    units = _units()
    types = {eid: e.get("type") for cat in catalogs.values() for eid, e in cat["entries"].items()}
    holders: dict[str, list[str]] = {}
    for name, cat in catalogs.items():
        for eid, e in cat["entries"].items():
            if not ID.match(eid) or not eid.startswith(PREFIX[name] + ":"):
                out.append(f"{eid}: malformed or wrong prefix for {name}")
            if e.get("type") != TYPE[name]:
                out.append(f"{eid}: type {e.get('type')} in {name}")
            for lang in ("it", "en"):
                if not (e.get("names") or {}).get(lang):
                    out.append(f"{eid}: no {lang} name")
                d = (e.get("description") or {}).get(lang) or ""
                if len(d) > MAX_DESCRIPTION_CHARS or len(d.split()) > MAX_DESCRIPTION_WORDS:
                    out.append(f"{eid}: {lang} description too long ({len(d.split())} words)")
            for u in e.get("attested", []):
                if u not in units:
                    out.append(f"{eid}: unknown unit {u}")
            for u, lab in (e.get("labels") or {}).items():
                if u not in e.get("attested", []):
                    out.append(f"{eid}: label on unattested {u}")
                if not isinstance(lab, dict) or not isinstance(lab.get("editions"), dict):
                    out.append(f"{eid}: label {u} malformed")
                    continue
                if lab.get("as") not in ("name", "designation"):
                    out.append(f"{eid}: label {u} as {lab.get('as')}")
                if not lab["editions"]:
                    out.append(f"{eid}: label {u} in no edition")
                for ed, text in lab["editions"].items():
                    if ed not in EDITIONS:
                        out.append(f"{eid}: label {u} unknown edition {ed}")
                    if not isinstance(text, str) or not text.strip() or len(text.split()) > 6:
                        out.append(f"{eid}: label {u} {ed} empty, not text, or longer than six words")
            jev_att = e.get("jev_attested", [])
            if (not isinstance(jev_att, list) or not all(isinstance(u, str) for u in jev_att)
                    or not set(jev_att) <= set(e.get("attested", [])) or len(set(jev_att)) != len(jev_att)):
                out.append(f"{eid}: jev_attested must be distinct units of attested")
            elif jev_att and not any(str(ev).startswith("jev:") for ev in e.get("evidence", [])):
                out.append(f"{eid}: jev_attested without jev: evidence")
            mentioned = e.get("mentioned", [])
            if not isinstance(mentioned, list) or not all(isinstance(u, str) for u in mentioned):
                out.append(f"{eid}: mentioned is not a list of unit keys")
                mentioned = []
            if len(set(mentioned)) != len(mentioned):
                out.append(f"{eid}: mentioned units repeat")
            for u in mentioned:
                if u not in units:
                    out.append(f"{eid}: unknown mentioned unit {u}")
                elif u in e.get("attested", []):
                    out.append(f"{eid}: mentioned unit {u} is already attested")
            if not e.get("evidence"):
                out.append(f"{eid}: no evidence")
            for ev in e.get("evidence", []):
                if not _evidence_ok(ev, sources):
                    out.append(f"{eid}: unknown evidence {ev}")
                elif ev.startswith("nv:") and ev[3:] not in units:
                    out.append(f"{eid}: evidence verse {ev} is not a unit")
            if e.get("kind") not in KINDS.get(e.get("type"), set()):
                out.append(f"{eid}: kind {e.get('kind')} not allowed for a {e.get('type')}")
            if e.get("qid") is not None:
                if not QID.match(str(e["qid"])):
                    out.append(f"{eid}: malformed qid {e['qid']}")
                holders.setdefault(str(e["qid"]), []).append(eid)
            for r in e.get("relations", []):
                if r["rel"] not in TARGET_TYPE:
                    out.append(f"{eid}: unknown relation {r['rel']}")
                if not r.get("evidence") or any(not EVIDENCE.match(str(ev)) for ev in r["evidence"]):
                    out.append(f"{eid}: relation {r['rel']} {r['target']} without known evidence")
                if r["target"] not in seen:
                    out.append(f"{eid}: relation {r['rel']} to missing {r['target']}")
                    continue
                if SOURCE_TYPE.get(r["rel"]) not in (None, e.get("type")):
                    out.append(f"{eid}: {r['rel']} needs a {SOURCE_TYPE[r['rel']]} as its source")
                if SOURCE_KIND.get(r["rel"]) not in (None, e.get("kind")):
                    out.append(f"{eid}: {r['rel']} needs a source of kind {SOURCE_KIND[r['rel']]}")
                want = TARGET_TYPE.get(r["rel"])
                want = e.get("type") if want == "same" else want
                if want and types[r["target"]] != want:
                    out.append(f"{eid}: {r['rel']} needs a {want}, {r['target']} is a {types[r['target']]}")
    for qid, eids in holders.items():
        if len(eids) > 1:
            out += [f"{eid}: qid {qid} shared with {', '.join(x for x in eids if x != eid)}" for eid in eids]
    return out


CONJ_RELS = {"possibly_same_as", "possibly_attested_at"}
STANCES = {"identifies", "suggests", "doubts", "rejects"}
STATUSES = {"supported", "disputed", "rejected", "doubted", "unsupported"}
LOCATOR = {"bj": re.compile(r"^bj:(note:[0-9]?[A-Za-z]+\.[^#\s]+|intro:[A-Za-z0-9-]+)(#p\d+)?$"),
           "ndeib": re.compile(r"^ndeib:[A-ZÀ-ÖØ-Ý0-9][A-ZÀ-ÖØ-Ý0-9 ,'’().~-]*(#[0-9IVX]+)?$"), "tipnr": re.compile(r"^tipnr:\S+@\S+$"),
           "reviewer": re.compile(r"^reviewer:\S+$"),
           "pub": re.compile(r"^pub:[a-zà-ÿ][a-z0-9à-ÿ]*(?:-[a-z0-9à-ÿ]+)*-\d{4}[a-z]?(#[^\s#]+)?$")}


def publication_problems(sources: dict[str, dict]) -> list[str]:
    """Every publication listed in sources.json: a well-formed pub: key, a title and an authority."""
    out = []
    for key, v in sources.items():
        if not key.startswith("pub:"):
            continue
        if not LOCATOR["pub"].match(key) or "#" in key:
            out.append(f"sources.json: publication key {key!r}")
        if not v.get("title") or v.get("authority") not in ("authoritative", "non-authoritative"):
            out.append(f"sources.json: {key} needs a title and an authority")
    return out


def conjecture_problems(eid: str, e: dict, ids: set[str], sources: dict[str, dict],
                        attested_of: dict[str, list[str]] | None = None) -> list[str]:
    """An entry's conjectures: a known relation and target, a status, and opinions each with a
    known source, a well-formed locator, a stance and a short summary in our own words. A
    conjecture must not already be in `attested`: two possibly-same entries share no unit, and a
    possibly-attested unit is not attested."""
    out: list[str] = []
    attested_of = attested_of or {}
    for c in e.get("conjectures") or []:
        if not isinstance(c, dict):
            out.append(f"{eid}: conjecture malformed")
            continue
        if c.get("rel") not in CONJ_RELS or (c.get("target") not in ids if c.get("rel") == "possibly_same_as"
                                             else c.get("unit") not in _units()):
            out.append(f"{eid}: conjecture {c.get('rel')} {c.get('target') or c.get('unit')}")
        if c.get("status") not in STATUSES:
            out.append(f"{eid}: conjecture status {c.get('status')}")
        if not c.get("opinions"):
            out.append(f"{eid}: conjecture {c.get('target') or c.get('unit')} without opinions")
        shared = set(e.get("attested") or []) & set(attested_of.get(c.get("target"), []))
        if c.get("rel") == "possibly_same_as" and shared:
            out.append(f"{eid}: conjecture {c['target']} already shares attested {sorted(shared)}")
        if c.get("rel") == "possibly_attested_at" and c.get("unit") in (e.get("attested") or []):
            out.append(f"{eid}: conjecture unit {c['unit']} is already attested")
        for o in c.get("opinions") or []:
            by = str(o.get("by", ""))
            src = by.split(":")[0]
            if src not in sources or src not in LOCATOR or not LOCATOR[src].match(by):
                out.append(f"{eid}: conjecture opinion by {by!r}")
            elif src == "pub" and sources.get(by.split("#")[0], {}).get("authority") not in ("authoritative", "non-authoritative"):
                out.append(f"{eid}: publication {by.split('#')[0]!r} not listed in sources.json with its authority")
            if o.get("says") not in STANCES:
                out.append(f"{eid}: conjecture opinion says {o.get('says')!r}")
            summ = o.get("summary") or ""
            if not summ or len(summ) > 160 or len(summ.split()) > 20:
                out.append(f"{eid}: conjecture opinion summary missing or too long")
    return out


ANON = re.compile(r"^anon:[a-z0-9]+(?:-[a-z0-9]+)*\.[a-z0-9]+(?:-[a-z0-9]+)*$")
TIES = {"spouse_of", "child_of", "parent_of", "sibling_of"}


def unnamed_problems(unnamed: dict, catalogs: dict[str, dict]) -> list[str]:
    """data/unnamed.json: persons no edition names, kept apart from the catalogs."""
    out: list[str] = []
    units = _units()
    ids = {eid for cat in catalogs.values() for eid in cat["entries"]}
    for key, e in unnamed.items():
        if not ANON.match(key):
            out.append(f"{key}: malformed key")
        if e.get("type") != "person":
            out.append(f"{key}: type {e.get('type')}")
        units_of = list(e.get("attested") or []) + list(e.get("implied_by") or [])
        if not units_of:
            out.append(f"{key}: neither attested nor implied")
        for u in units_of:
            if u not in units:
                out.append(f"{key}: unknown unit {u}")
        for ev in e.get("evidence") or [None]:
            if not ev or not ev.startswith("nv:") or ev[3:] not in units:
                out.append(f"{key}: evidence {ev}")
        tie = e.get("tie")
        if tie is not None and not isinstance(tie, dict):
            out.append(f"{key}: tie malformed")
        elif tie and (tie.get("rel") not in TIES or tie.get("target") not in ids):
            out.append(f"{key}: tie {tie}")
        for lang in ("it", "en"):
            d = (e.get("description") or {}).get(lang) or ""
            if not d or len(d) > 120 or len(d.split()) > 15:
                out.append(f"{key}: {lang} description missing or too long")
    return out


HEX64 = re.compile(r"[0-9a-f]{64}")
HEX8 = re.compile(r"[0-9a-f]{8}")
UNIT_KEY = re.compile(r"^(btu:\S+?)(@(?:GREEK|HEBREW))?$")
TOP_KEYS = frozenset({"$comment", "edition", "units"})
UNIT_KEYS = frozenset({"hash", "mentions"})
MENTION_KEYS = frozenset({"start", "end", "check", "entry", "candidates", "by"})
JEV_GROUPS = frozenset({"person+place", "persons-several", "places-several", "person-one", "place-one", "christus"})
JEV_KEYS = frozenset({"start", "end", "check", "choice", "candidates", "p", "group", "model", "date"})


def _unit_key_ok(key: str, units: set[str] | frozenset[str]) -> bool:
    """A known unit; a tradition suffix (@GREEK, @HEBREW) only on Esther's."""
    k = UNIT_KEY.match(key)
    return bool(k) and k.group(1) in units and (not k.group(2) or k.group(1).startswith("btu:est."))


def _unknown_keys(where: str, d: dict, allowed: frozenset[str]) -> list[str]:
    return [f"{where}: unknown property" for k in d if k not in allowed]


def _id_problems(where: str, m: dict, ids: set[str]) -> list[str]:
    if "entry" in m:
        e = m["entry"]
        return [] if isinstance(e, str) and e in ids else [f"{where}: unknown entry {e!r}"]
    c = m["candidates"]
    if not isinstance(c, list) or not c:
        return [f"{where}: candidates empty"]
    if not all(isinstance(x, str) for x in c):
        return [f"{where}: candidates must be id strings"]
    out = [] if c == sorted(set(c)) else [f"{where}: candidates not sorted and unique"]
    return out + [f"{where}: unknown candidate {x}" for x in c if x not in ids]


def _mention_problems(where: str, m: object, ids: set[str]) -> list[str]:
    if not isinstance(m, dict):
        return [f"{where}: mention malformed"]
    out = []
    s, e = m.get("start"), m.get("end")
    if not (isinstance(s, int) and isinstance(e, int) and not isinstance(s, bool) and not isinstance(e, bool)
            and 0 <= s < e):
        out.append(f"{where}: span {s}-{e} (need 0 <= start < end)")
    if not isinstance(m.get("check"), str) or not HEX8.fullmatch(m["check"]):
        out.append(f"{where}: check {m.get('check')!r} is not 8 lowercase hex digits")
    if ("entry" in m) == ("candidates" in m):
        out.append(f"{where}: needs entry or candidates, not both nor neither")
    else:
        out += _id_problems(where, m, ids)
    if "by" in m and (m["by"] != "jev" or "entry" not in m):
        out.append(f"{where}: by is only \"jev\", on a settled mention")
    return out + _unknown_keys(where, m, MENTION_KEYS)


def _int(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _jev_decision_problems(where: str, d: object, ids: set[str]) -> list[str]:
    """Every field is type-checked before it is compared, hashed or matched: a malformed value is a
    problem, never an exception."""
    if not isinstance(d, dict):
        return [f"{where}: decision malformed"]
    out = _unknown_keys(where, d, JEV_KEYS)
    s, e = d.get("start"), d.get("end")
    if not (isinstance(s, int) and isinstance(e, int) and not isinstance(s, bool) and not isinstance(e, bool)
            and 0 <= s < e):
        out.append(f"{where}: span {s}-{e} (need 0 <= start < end)")
    if not isinstance(d.get("check"), str) or not HEX8.fullmatch(d["check"]):
        out.append(f"{where}: check is not 8 lowercase hex digits")
    c = d.get("candidates")
    if not isinstance(c, list) or not c or not all(isinstance(x, str) and x in ids for x in c) or c != sorted(set(c)):
        out.append(f"{where}: candidates must be the mention's known ids, sorted and unique")
        c = []
    if "choice" not in d:
        out.append(f"{where}: no choice (null for none)")
    elif d["choice"] is not None and (not isinstance(d["choice"], str) or d["choice"] not in c):
        out.append(f"{where}: choice {d.get('choice')!r} is neither null (none) nor one of the candidates")
    p = d.get("p")
    if not isinstance(p, (int, float)) or isinstance(p, bool) or not 0 <= p <= 1:
        out.append(f"{where}: p is not a probability")
    if not isinstance(d.get("group"), str) or d["group"] not in JEV_GROUPS:
        out.append(f"{where}: unknown group {d.get('group')!r}")
    if not isinstance(d.get("model"), str) or not re.fullmatch(r"[a-z0-9.-]+", d.get("model") or ""):
        out.append(f"{where}: model is not a model id")
    if not isinstance(d.get("date"), str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.get("date") or ""):
        out.append(f"{where}: date is not YYYY-MM-DD")
    return out


def jev_problems(doc: object, ids: set[str], units: set[str] | frozenset[str]) -> list[str]:
    """data/curated/jev_mentions.json: by unit key, Jev's decisions on mentions under review: span, check,
    the candidates, the choice (an id among them, or null for none), its probability, group, model, date."""
    if not isinstance(doc, dict) or not isinstance(doc.get("units"), dict):
        return ["jev_mentions: units is not an object"]
    out = _unknown_keys("jev_mentions", doc, frozenset({"$comment", "cutoffs", "units"}))
    cutoffs = doc.get("cutoffs")
    if (not isinstance(cutoffs, dict) or set(cutoffs) != set(JEV_GROUPS)
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in cutoffs.values())):
        out.append("jev_mentions: cutoffs must give each group a probability")
        cutoffs = {}
    for key, ds in doc["units"].items():
        where = f"jev_mentions {key!r}" if not isinstance(key, str) else f"jev_mentions {key}"
        if not isinstance(key, str) or not _unit_key_ok(key, units):
            out.append(f"{where}: not a known unit")
        if not isinstance(ds, list) or not ds:
            out.append(f"{where}: no decisions")
            continue
        spans = [(d["start"], d["end"]) for d in ds  # well-formed spans only: a malformed one is reported below
                 if isinstance(d, dict) and _int(d.get("start")) and _int(d.get("end"))]
        for span in sorted({s for s in spans if spans.count(s) > 1}, key=str):
            out.append(f"{where}: more than one decision for span {span[0]}-{span[1]}")
        for i, d in enumerate(ds):
            out += _jev_decision_problems(f"{where} #{i}", d, ids)
            ok = isinstance(d, dict) and isinstance(d.get("group"), str)  # a malformed group is reported above
            p, cut = (d.get("p"), cutoffs.get(d["group"])) if ok else (None, None)
            if isinstance(p, (int, float)) and isinstance(cut, (int, float)) and p < cut:
                out.append(f"{where} #{i}: p {p} is below the {d.get('group')} cutoff {cut}")
    return out


def mention_problems(doc: dict, ids: set[str], units: set[str] | frozenset[str], name: str,
                     curated: bool = False) -> list[str]:
    """A mentions file: the edition, and per unit key (a CBTUDR unit, with @GREEK/@HEBREW for Esther's
    two texts) its hash and mentions. The text is private, so spans are checked only for their shape."""
    if not isinstance(doc, dict):
        return [f"{name}: document is not an object"]
    out = []
    if doc.get("edition") != "NVBSE":
        out.append(f"{name}: edition {doc.get('edition')!r}")
    out += _unknown_keys(name, doc, TOP_KEYS)
    if not isinstance(doc.get("units"), dict):
        return out + [f"{name}: units is not an object"]
    for key, u in doc["units"].items():
        where = f"{name} {key}"
        if not _unit_key_ok(key, units):
            out.append(f"{where}: not a known unit (a tradition suffix only on Esther)")
        if not isinstance(u, dict) or not isinstance(u.get("mentions"), list):
            out.append(f"{where}: malformed")
            continue
        out += _unknown_keys(where, u, UNIT_KEYS)
        if not isinstance(u.get("hash"), str) or not HEX64.fullmatch(u["hash"]):
            out.append(f"{where}: hash is not 64 lowercase hex digits")
        if not u["mentions"] and not curated:
            out.append(f"{where}: no mentions")
        for i, m in enumerate(u["mentions"]):
            out += _mention_problems(f"{where} #{i}", m, ids)
    return out


ALLOWED_STRING = re.compile(r"NVBSE|jev|(bpers|bplace):\S+|btu:\S+?(@(GREEK|HEBREW))?|[0-9a-f]+")


def mention_text_problems(doc: object, name: str, path: str = "") -> list[str]:
    """Every string in a mentions file, but `$comment`, is NVBSE, an entry id, a unit key or lowercase hex,
    and every property name is a unit key (under /units) or one the format defines: a regeneration can
    never commit the edition's text. A refused property is not looked into."""
    out: list[str] = []
    if isinstance(doc, dict):
        for k, v in doc.items():
            if path == "/units" and not ALLOWED_STRING.fullmatch(str(k)):
                out.append(f"{name} {path}: key {str(k)[:20]!r} is not a unit key")
                continue
            if path != "/units" and k not in TOP_KEYS | UNIT_KEYS | MENTION_KEYS:
                out.append(f"{name} {path}: property {str(k)[:20]!r} is not part of the format")
                continue
            if k != "$comment":
                out += mention_text_problems(v, name, f"{path}/{k}")
    elif isinstance(doc, list):
        for i, v in enumerate(doc):
            out += mention_text_problems(v, name, f"{path}[{i}]")
    elif isinstance(doc, str) and not ALLOWED_STRING.fullmatch(doc):
        out.append(f"{name} {path}: string {doc[:20]!r} is neither an id, a unit key nor hex")
    return out


def mention_file_problems(ids: set[str]) -> list[str]:
    from extract_mentions import merged_mentions
    gen_path = ROOT / "data/mentions/nvbse.json"
    cur_path = ROOT / "data/mentions/nvbse_curated.json"
    if not gen_path.exists():
        return []
    units = _units()
    gen = json.loads(gen_path.read_text(encoding="utf-8"))
    cur = json.loads(cur_path.read_text(encoding="utf-8")) if cur_path.exists() else {"edition": "NVBSE", "units": {}}
    return mention_docs_problems(gen, cur, ids, units)


def _well_formed(doc: object) -> bool:
    if not isinstance(doc, dict):
        return False
    units = doc.get("units")
    return isinstance(units, dict) and all(isinstance(u, dict) and isinstance(u.get("mentions"), list)
                                           for u in units.values())


def mention_docs_problems(gen: dict, cur: dict, ids: set[str], units: set[str] | frozenset[str]) -> list[str]:
    """The generated and curated mentions files, and their merge when both are well formed (a malformed
    one is reported, not merged)."""
    from extract_mentions import merged_mentions
    out = mention_text_problems(gen, "nvbse.json") + mention_text_problems(cur, "nvbse_curated.json")
    out += mention_problems(gen, ids, units, "nvbse.json") + mention_problems(cur, ids, units, "nvbse_curated.json", True)
    if _well_formed(gen) and _well_formed(cur):
        out += mention_problems(merged_mentions(gen, cur), ids, units, "merged")
    return out


def disputed_problems(doc: dict, entries: dict[str, dict]) -> list[str]:
    """data/curated/disputed_sites.json: a list of place ids that exist, each once."""
    ids = doc.get("entries")
    if not isinstance(ids, list):
        return ["disputed_sites: entries is not a list"]
    out = [f"disputed_sites {i}: listed twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for i in dict.fromkeys(ids):
        e = entries.get(i) if isinstance(i, str) else None
        if e is None:
            out.append(f"disputed_sites {i}: no such entry")
        elif e.get("type") != "place":
            out.append(f"disputed_sites {i}: a {e.get('type')}, not a place")
    return out


def detail_problems(doc: dict, entries: dict[str, dict], disputed: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """data/details.json: ids exist and are reviewed or adjudicated; ranges; plain-text credits, no placeholder;
    no coords for a person or a disputed site."""
    out: list[str] = []
    for eid, d in doc.get("entries", {}).items():
        e = entries.get(eid)
        if e is None:
            out.append(f"details {eid}: no such entry")
            continue
        if e.get("qid_status") not in ("reviewed", "adjudicated"):
            out.append(f"details {eid}: qid_status {e.get('qid_status')!r} is not reviewed or adjudicated")
        c = d.get("coords")
        if c is not None:
            if eid in disputed:
                out.append(f"details {eid}: coordinates on a disputed site")
            if e.get("type") != "place":
                out.append(f"details {eid}: coordinates on a {e.get('type')}")
            lat, lon = c.get("lat"), c.get("lon")
            if not isinstance(lat, (int, float)) or isinstance(lat, bool) or not -90 <= lat <= 90:
                out.append(f"details {eid}: lat {lat!r} out of range")
            if not isinstance(lon, (int, float)) or isinstance(lon, bool) or not -180 <= lon <= 180:
                out.append(f"details {eid}: lon {lon!r} out of range")
        img = d.get("image")
        if img is not None:
            if "license_url" in img and not re.match(r"^https?://\S+$", str(img["license_url"])):
                out.append(f"details {eid}: license_url is not http(s)")
            author = str(img.get("author", ""))
            if re.search(r"<[^>]*>", author):
                out.append(f"details {eid}: HTML in author")
            if re.fullmatch(r"(?i)(unknown author|unknown artist|anonymous|\s)+", author):
                out.append(f"details {eid}: placeholder author")
            if len(author) > 200 or re.search(r"[{};]", author):
                out.append(f"details {eid}: author is not a plain credit")
            if not author and str(img.get("license", "")).lower().startswith("cc by"):
                out.append(f"details {eid}: CC BY image without an author")
    return out


def main() -> int:
    catalogs = {n: json.loads((ROOT / "data" / f"{n}.json").read_text(encoding="utf-8")) for n in PREFIX}
    src_path = ROOT / "data/curated/sources.json"
    sources = json.loads(src_path.read_text(encoding="utf-8"))["sources"] if src_path.exists() else {}
    p = problems(catalogs, sources)
    ids = {eid for cat in catalogs.values() for eid in cat["entries"]}
    attested_of = {eid: e.get("attested", []) for cat in catalogs.values() for eid, e in cat["entries"].items()}
    p += publication_problems(sources)
    for cat in catalogs.values():
        for eid, e in cat["entries"].items():
            p += conjecture_problems(eid, e, ids, sources, attested_of)
    u_path = ROOT / "data/unnamed.json"
    if u_path.exists():
        p += unnamed_problems(json.loads(u_path.read_text(encoding="utf-8"))["entries"], catalogs)
    p += mention_file_problems(ids)
    jev_path = ROOT / "data/curated/jev_mentions.json"
    if jev_path.exists():
        p += jev_problems(json.loads(jev_path.read_text(encoding="utf-8")), ids, _units())
    all_entries = {eid: e for cat in catalogs.values() for eid, e in cat["entries"].items()}
    ds_path = ROOT / "data/curated/disputed_sites.json"
    disputed: set[str] = set()
    if ds_path.exists():
        ds = json.loads(ds_path.read_text(encoding="utf-8"))
        p += disputed_problems(ds, all_entries)
        disputed = {i for i in ds.get("entries") or [] if isinstance(i, str)}
    d_path = ROOT / "data/details.json"
    if d_path.exists():
        p += detail_problems(json.loads(d_path.read_text(encoding="utf-8")), all_entries, disputed)
    for x in p:
        print(x)
    print(f"{sum(len(c['entries']) for c in catalogs.values())} entries, {len(p)} problems")
    return 1 if p else 0


if __name__ == "__main__":
    sys.exit(main())
