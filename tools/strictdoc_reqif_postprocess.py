#!/usr/bin/env python3
"""ReqIF export post-processor for the strictdoc plugin (WP3).

An opt-in pipeline step between StrictDoc's ReqIF export and the
ALM. It is OFF by default: the tool refuses to run unless at least
one operation is selected, so it can never become a silent,
always-on transformation.

Operations:

--stabilise-ids
    Deterministically rewrite the SPEC-RELATION and
    SPEC-OBJECT-TYPE IDENTIFIERs — two of the IDENTIFIER classes
    StrictDoc re-mints on every export (measured on 0.31.0 and
    re-verified identical on the pinned 0.32.2, fix package 31;
    scheme verified feasible in
    docs/reviews/reqif-relation-id-fixcheck.md; the
    full measured stability boundary is stated in
    docs/design/extension-spec.md section 2.7 and recorded in
    docs/design/merge-and-reqif-postprocessing.md section 9,
    fix package 29):

    - SPEC-RELATION: new ID = "SPEC-RELATION-" + UUIDv5(NS,
      source SpecObject IDENTIFIER | target SpecObject IDENTIFIER |
      SpecRelationType LONG-NAME). The type LONG-NAME is used
      because the type IDENTIFIER itself is unstable. Relation IDs
      are referenced nowhere else in the file; replacement is
      guarded to exactly one occurrence. Two relations with the same
      (source, target, type) triple are unrepresentable under this
      derivation and abort the run instead of colliding.
    - SPEC-OBJECT-TYPE: new ID = <LONG-NAME>_<UUIDv5 hex>, derived
      from LONG-NAME + the type's attribute-definition LONG-NAME
      signature + the instance's ordinal within its identical-
      signature group (document order). Replacement is global (the
      ID is referenced from objects and embedded as the prefix of
      attribute-definition IDs, which therefore stabilise as a side
      effect, as the fix check measured: 70/70).

    Out of scope (unchanged, as in the fix check): SpecRelationType,
    SpecHierarchy, enum-value and enumeration-datatype-definition
    IDs, the ReqIF header ID, and all timestamps — these remain
    per-export transport values by design, before and after this
    pass. No ALM key may rest on them: the identifier classes an
    ALM correlation may key on are the SpecObject and
    Specification IDENTIFIERs, which under --reqif-enable-mid are
    the extension's MIDs, stable without this pass (without the
    flag they are re-minted too and no MID appears in the file).

--conversation
    Ensure the file carries a ProSTEP reqif-common
    EXCHANGE-CONVERSATION tool extension (ReqIF Implementation
    Guide, "How to represent a conversation identifier": the ID is
    created at the first export of a chain and never changed by
    following imports/exports). The ID is held in the extension
    state (--state required): minted once as "_" + UUID4, adopted
    from the file if the state has none and the file already carries
    one, and never changed afterwards. DOORS Next keys its
    definition-level update behaviour on this element (see
    docs/reviews/alm-reqif-ibm-doors.md, TS018430972).

--unescape-values
    Undo the Python-style unicode escaping the pinned StrictDoc
    ReqIF exporter applies to string attribute values
    (finding F-T4-1, fix package 26; the escaping is unchanged
    in 0.32.2, fix package 31). Measured surface on the
    pinned exporter (0.31.0 at fix package 26, re-verified
    identical on 0.32.2; Japanese + codepoint-range probe
    fixtures):
    the escaping appears in exactly one position — the THE-VALUE
    attribute of ATTRIBUTE-VALUE-STRING elements. LONG-NAME
    attribute values (e.g. a document title on SPECIFICATION) and
    all element text carry raw UTF-8 and are NOT escaped, so they
    are out of scope and untouched. Within THE-VALUE the exporter
    writes U+007F–U+00FF as \\xXX, U+0100–U+FFFF as \\uXXXX and
    codepoints above U+FFFF as \\UXXXXXXXX (eight digits — no
    surrogate pairs were observed in this position; a \\uXXXX
    surrogate pair is nevertheless decoded if one appears).
    Without this pass a standard ReqIF consumer ingests the
    literal backslash sequences, so non-ASCII requirement text
    reaches the ALM side garbled while XSD validation stays green.

    The pass decodes those sequences back to the real characters
    (written as UTF-8; a decoded character that needs escaping in
    an XML attribute value — &, <, >, ", tab, CR, LF — is written
    as the corresponding entity or character reference) and
    reports how many sequences it decoded. Identifiers are ASCII
    and never contain these sequences; the identifier sets of the
    file are unchanged (test-measured).

    The target values are located through the parsed XML tree
    (namespace-agnostic local-name matching, like the other
    operations): the THE-VALUE attributes of ATTRIBUTE-VALUE-
    STRING elements, in document order, paired with their
    raw-text spans by a markup scanner that skips comments, CDATA
    sections and processing instructions — spellings inside a
    comment are not markup and are never touched or counted, and
    a serialization that binds the ReqIF namespace to a prefix
    is found just the same. Each raw span is verified against
    its parsed value before any edit; a mismatch refuses the
    run rather than rewriting unguarded. Replacements are span
    edits on the original text, so bytes outside the edited
    attribute values — comments, formatting, attribute order —
    remain identical. The file I/O is byte-exact (fix package
    28): input is read and output written as UTF-8 bytes with
    no newline translation, so CRLF line endings outside the
    edited values are preserved exactly, and no trailing
    newline is added or removed.

    Decoding is a left-to-right escape scan (fix package 27,
    reworking the raw-text matcher of fix package 26 after its
    confirmation review). The exporter spells a literal
    backslash in the source text by doubling it, and the scan
    honours that: a doubled backslash consumes both characters
    and yields one literal backslash, and the text after it is
    plain — so source text that literally contains an ASCII
    \\uXXXX sequence survives the round trip as exactly that
    literal. (Fix package 26 documented such a literal as
    indistinguishable after stock export; that was wrong — the
    doubling IS the distinguishing mark, and the old matcher
    corrupted the literal by reading its second backslash as an
    escape introducer.) Collapsed doubled backslashes are
    reported separately as preserved literals, not as decoded
    sequences. The other escapes the exporter emits (\\t, \\n,
    \\r, ...) are skipped as units and left exactly as written.

    Residual ambiguity, stated precisely: any escape the pass
    RETAINS is indistinguishable after one pass from the
    collapsed literal spelling of the same sequence. The pass
    retains two classes of escape: the control escapes (\\t,
    \\n, \\r, ...), which are skipped as units and left as
    written, and the escapes for code points that cannot
    appear in XML 1.0 (e.g. \\ufffe for U+FFFE), which are
    retained because the decoded character is not
    representable. So an actual tab (spelled \\t by the
    exporter, retained) and a source literal backslash + t
    (spelled \\\\t by the exporter, its doubling collapsed by
    the scan) both yield \\t in the output; an actual U+FFFE
    (spelled \\ufffe, retained) and a source literal \\ufffe
    (spelled \\\\ufffe, collapsed) both yield \\ufffe. The two
    members of each pair are indistinguishable in the output.
    The printed counts are the operator's visibility into how
    much decoding and collapsing happened. Recommended
    whenever an ALM will consume ReqIF text containing
    non-ASCII content.

    Detection of an existing conversation element is
    namespace-URI-aware (Codex WP3 review, Medium): the element is
    matched by its expanded name ({http://www.prostep.org/reqif}
    EXCHANGE-CONVERSATION) in the parsed tree, never by prefix
    spelling. A file may bind the reqif-common URI to any prefix —
    or to a default namespace — and it is the same element; an
    earlier prefix-literal matcher missed such files, minted a
    second ID and emitted a duplicate element. The raw-text rewrite
    used for alignment locates the identifier through the file's
    own spelling of the element names. The other operations are
    likewise namespace-agnostic: they match parsed local names.
    Only the insertion anchors and the inserted block use literal
    spellings (the canonical unprefixed core tags StrictDoc emits,
    matched prefix-tolerantly, and the canonical reqif-common
    prefix, whose namespace the inserted block itself declares).
    A fresh TOOL-EXTENSIONS block is inserted after </CORE-CONTENT>:
    the ReqIF schema's root sequence is THE-HEADER, CORE-CONTENT,
    TOOL-EXTENSIONS?, and placing the block before CORE-CONTENT is
    a schema error (verified against the bundled ReqIF XSD; see
    docs/design/review-fixes-2.md).

The --stabilise-ids and --conversation operations are idempotent:
running them on their own output changes nothing.
--unescape-values is likewise a no-op on its own output except for
values whose source text literally contained an escape-shaped
sequence (the ambiguity above). The input file is never modified;
--out is a separate path.

Standard library only.
"""

import argparse
import json
import re
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from strictdoc_mid_guard import refuse_bad_state

NS = uuid.uuid5(uuid.NAMESPACE_DNS, "aidlc-strictdoc.reqif-postprocess")

CONVERSATION_BLOCK = (
    "  <TOOL-EXTENSIONS>\n"
    '    <REQ-IF-TOOL-EXTENSION xmlns:reqif-common="http://www.prostep.org/reqif">\n'
    "      <reqif-common:EXCHANGE-CONVERSATION>\n"
    "        <reqif-common:IDENTIFIER>{cid}</reqif-common:IDENTIFIER>\n"
    "      </reqif-common:EXCHANGE-CONVERSATION>\n"
    "    </REQ-IF-TOOL-EXTENSION>\n"
    "  </TOOL-EXTENSIONS>\n"
)
CONVERSATION_INNER = (
    '    <REQ-IF-TOOL-EXTENSION xmlns:reqif-common="http://www.prostep.org/reqif">\n'
    "      <reqif-common:EXCHANGE-CONVERSATION>\n"
    "        <reqif-common:IDENTIFIER>{cid}</reqif-common:IDENTIFIER>\n"
    "      </reqif-common:EXCHANGE-CONVERSATION>\n"
    "    </REQ-IF-TOOL-EXTENSION>\n"
)


def local(tag: str) -> str:
    # Expanded names ({uri}local) from the parsed tree and
    # prefix:local spellings from raw text both reduce to the
    # local name.
    return tag.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def stabilise_relations(text: str, root) -> tuple[str, int]:
    type_names: dict[str, str] = {}
    for el in root.iter():
        if local(el.tag) == "SPEC-RELATION-TYPE":
            type_names[el.get("IDENTIFIER")] = el.get("LONG-NAME")
    seen: dict[tuple, str] = {}
    changed = 0
    for el in root.iter():
        if local(el.tag) != "SPEC-RELATION":
            continue
        refs: dict[str, list[str]] = {}
        for child in el.iter():
            cname = local(child.tag)
            if cname in ("SPEC-OBJECT-REF", "SPEC-RELATION-TYPE-REF") and child.text:
                refs.setdefault(cname, []).append(child.text.strip())
        obj_refs = refs.get("SPEC-OBJECT-REF", [])
        type_ref = (refs.get("SPEC-RELATION-TYPE-REF") or [None])[0]
        if len(obj_refs) < 2 or type_ref not in type_names:
            raise SystemExit(f"unparseable SPEC-RELATION {el.get('IDENTIFIER')}")
        key = (obj_refs[0], obj_refs[1], type_names[type_ref])
        old = el.get("IDENTIFIER")
        if key in seen and seen[key] != old:
            raise SystemExit(
                "duplicate (source, target, type) relation triple is "
                f"unrepresentable under deterministic IDs: {key}"
            )
        seen[key] = old
        new = "SPEC-RELATION-" + str(uuid.uuid5(NS, "|".join(key)))
        if new == old:
            continue
        occurrences = text.count(old)
        if occurrences != 1:
            raise SystemExit(
                f"relation ID {old} occurs {occurrences} times, expected 1; "
                "refusing an unguarded rewrite"
            )
        text = text.replace(old, new)
        changed += 1
    return text, changed


def stabilise_types(text: str, root) -> tuple[str, int]:
    groups: dict[tuple, int] = {}
    changed = 0
    for el in root.iter():
        if local(el.tag) != "SPEC-OBJECT-TYPE":
            continue
        long_name = el.get("LONG-NAME")
        signature = tuple(sorted(
            d.get("LONG-NAME")
            for d in el.iter()
            if local(d.tag).startswith("ATTRIBUTE-DEFINITION-")
            and not local(d.tag).endswith("-REF")
        ))
        group_key = (long_name, signature)
        ordinal = groups.get(group_key, 0)
        groups[group_key] = ordinal + 1
        old = el.get("IDENTIFIER")
        derived = uuid.uuid5(NS, f"{long_name}|{','.join(signature)}|{ordinal}")
        new = f"{long_name}_{derived.hex}"
        if new == old:
            continue
        occurrences = len(re.findall(re.escape(old) + r"(?![0-9a-fA-F])", text))
        if occurrences == 0:
            raise SystemExit(f"type ID {old} not found in raw text")
        text = re.sub(re.escape(old) + r"(?![0-9a-fA-F])", new, text)
        changed += 1
    return text, changed


_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_ESCAPE_WIDTHS = {"x": 2, "u": 4, "U": 8}


def _xml_attr_char(ch: str) -> str | None:
    """The spelling of one decoded character inside an XML
    attribute value, or None if the character cannot appear in
    XML 1.0 at all (the escape is then left as written)."""
    if ch == "&":
        return "&amp;"
    if ch == "<":
        return "&lt;"
    if ch == ">":
        return "&gt;"
    if ch == '"':
        return "&quot;"
    if ch == "\t":
        return "&#9;"
    if ch == "\n":
        return "&#10;"
    if ch == "\r":
        return "&#13;"
    code = ord(ch)
    if code < 0x20 or code in (0xFFFE, 0xFFFF):
        return None
    return ch


def decode_escapes(value: str) -> tuple[str, int, int]:
    """Decode the measured unicode-escape family (\\xXX, \\uXXXX,
    \\UXXXXXXXX) in one THE-VALUE string, scanning left to right.
    Returns (new_value, sequences_decoded, backslashes_collapsed);
    a \\uXXXX surrogate pair counts as two sequences and yields
    one character.

    The scan is a proper escape scan, honouring the exporter's
    own spelling rules (fix package 27): a doubled backslash
    consumes both characters and yields one literal backslash —
    the text after it is plain, so a source literal such as
    \\u304b (exported with its backslash doubled) is preserved
    as that literal and counted as a collapsed backslash, never
    as a decoded sequence. The other escapes the exporter emits
    (\\t, \\n, \\r, ...) and any other backslash unit are skipped
    as units and left exactly as written. An escape naming a
    lone surrogate, an out-of-range codepoint or a character
    XML 1.0 cannot hold is left as written and not counted; a
    backslash at the end of the value is copied verbatim."""
    out: list[str] = []
    decoded = 0
    collapsed = 0
    i = 0
    n = len(value)
    while i < n:
        ch = value[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            out.append("\\")  # trailing lone backslash
            i += 1
            continue
        nxt = value[i + 1]
        if nxt == "\\":
            out.append("\\")
            collapsed += 1
            i += 2
            continue
        width = _ESCAPE_WIDTHS.get(nxt)
        if width is None:
            # \t, \n, \r and every other backslash unit: skipped
            # as a unit, left exactly as written.
            out.append(value[i:i + 2])
            i += 2
            continue
        digits = value[i + 2:i + 2 + width]
        if len(digits) != width \
                or any(c not in _HEX_DIGITS for c in digits):
            # Backslash + x/u/U without well-formed hex digits is
            # not an escape: the backslash is a literal character.
            out.append("\\")
            i += 1
            continue
        end = i + 2 + width
        code = int(digits, 16)
        if nxt == "U" and (code > 0x10FFFF or 0xD800 <= code <= 0xDFFF):
            out.append(value[i:end])
            i = end
            continue
        if nxt == "u" and 0xD800 <= code <= 0xDBFF:
            # A high surrogate combines only with an immediately
            # following \uXXXX low surrogate.
            low_digits = value[end + 2:end + 6] \
                if value[end:end + 2] == "\\u" else ""
            if len(low_digits) == 4 \
                    and all(c in _HEX_DIGITS for c in low_digits) \
                    and 0xDC00 <= int(low_digits, 16) <= 0xDFFF:
                combined = 0x10000 + ((code - 0xD800) << 10) \
                    + (int(low_digits, 16) - 0xDC00)
                spelled = _xml_attr_char(chr(combined))
                if spelled is None:
                    out.append(value[i:end + 6])
                else:
                    out.append(spelled)
                    decoded += 2
                i = end + 6
                continue
            out.append(value[i:end])  # lone high surrogate
            i = end
            continue
        if nxt == "u" and 0xDC00 <= code <= 0xDFFF:
            out.append(value[i:end])  # lone low surrogate
            i = end
            continue
        spelled = _xml_attr_char(chr(code))
        if spelled is None:
            out.append(value[i:end])
            i = end
            continue
        out.append(spelled)
        decoded += 1
        i = end
    return "".join(out), decoded, collapsed


_XML_REF_RE = re.compile(
    r"&(#x[0-9a-fA-F]+|#X[0-9a-fA-F]+|#[0-9]+|amp|lt|gt|quot|apos);")
_XML_ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"',
                 "apos": "'"}


def _xml_unescape_attr(raw: str) -> str:
    """Resolve the entity and character references in a raw
    attribute value, for comparison against its parsed value."""
    def repl(m: re.Match) -> str:
        token = m.group(1)
        if token.startswith(("#x", "#X")):
            return chr(int(token[2:], 16))
        if token.startswith("#"):
            return chr(int(token[1:], 10))
        return _XML_ENTITIES[token]
    return _XML_REF_RE.sub(repl, raw)


_TAG_NAME_RE = re.compile(r"[^\s/>]+")
_ATTR_RE = re.compile(r"([^\s=/>]+)\s*(?:=\s*(\"[^\"]*\"|'[^']*'))?")


def _iter_start_tags(text: str):
    """Yield (tag_name, attrs) for every real start tag in
    document order. Comments, CDATA sections, processing
    instructions and declarations are skipped — spellings inside
    them are not markup. attrs is a list of (name, value_start,
    value_end): the span of the unquoted attribute value in
    text, or (name, None, None) for a valueless attribute. Tag
    and attribute parsing is character-based, so a ">" inside a
    quoted value cannot end the tag early."""
    i = 0
    n = len(text)
    while i < n:
        lt = text.find("<", i)
        if lt < 0:
            return
        if text.startswith("<!--", lt):
            end = text.find("-->", lt + 4)
            i = n if end < 0 else end + 3
            continue
        if text.startswith("<![CDATA[", lt):
            end = text.find("]]>", lt + 9)
            i = n if end < 0 else end + 3
            continue
        if text.startswith("<?", lt):
            end = text.find("?>", lt + 2)
            i = n if end < 0 else end + 2
            continue
        if text.startswith("<!", lt) or text.startswith("</", lt):
            end = text.find(">", lt + 2)
            i = n if end < 0 else end + 1
            continue
        m = _TAG_NAME_RE.match(text, lt + 1)
        if m is None:
            i = lt + 1
            continue
        name = m.group(0)
        j = m.end()
        attrs = []
        while j < n:
            while j < n and text[j] in " \t\r\n":
                j += 1
            if text.startswith("/>", j):
                j += 2
                break
            if j < n and text[j] == ">":
                j += 1
                break
            am = _ATTR_RE.match(text, j)
            if am is None or am.end() == j:
                j += 1
                continue
            if am.group(2) is not None:
                attrs.append((am.group(1), am.start(2) + 1,
                              am.end(2) - 1))
            else:
                attrs.append((am.group(1), None, None))
            j = am.end()
        yield name, attrs
        i = j


def unescape_values(text: str) -> tuple[str, int, int, int, int]:
    """Apply decode_escapes to every THE-VALUE attribute of every
    ATTRIBUTE-VALUE-STRING element — the only position measured
    to carry the escaping. The values in scope are located
    through the parsed tree (namespace-agnostic local names, so
    any namespace prefixing is found) and paired in document
    order with their raw-text spans; each raw span is verified
    against its parsed value, and the replacements are applied
    as span edits, so bytes outside the edited values are
    identical. A pairing or verification mismatch refuses the
    run: the pass never silently reports zero matches on a file
    whose string values carry escapes. Returns (new_text,
    sequences_decoded, values_decoded, backslashes_collapsed,
    values_collapsed)."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise SystemExit(
            f"--unescape-values: input is not well-formed XML "
            f"({exc}); refusing an unguarded rewrite")
    parsed_values: list[str | None] = []
    for el in root.iter():
        if local(el.tag) != "ATTRIBUTE-VALUE-STRING":
            continue
        value = None
        for key, val in el.attrib.items():
            if local(key) == "THE-VALUE":
                value = val
                break
        parsed_values.append(value)
    raw_spans: list[tuple[int, int] | None] = []
    for name, attrs in _iter_start_tags(text):
        if local(name) != "ATTRIBUTE-VALUE-STRING":
            continue
        span = None
        for attr_name, start, end in attrs:
            if local(attr_name) == "THE-VALUE" and start is not None:
                span = (start, end)
                break
        raw_spans.append(span)
    if len(parsed_values) != len(raw_spans):
        raise SystemExit(
            f"--unescape-values: parsed tree holds "
            f"{len(parsed_values)} ATTRIBUTE-VALUE-STRING element(s) "
            f"but the raw-text scan found {len(raw_spans)}; refusing "
            f"an unguarded rewrite")
    sequences = 0
    values = 0
    collapsed = 0
    collapsed_values = 0
    edits: list[tuple[int, int, str]] = []
    for parsed, span in zip(parsed_values, raw_spans):
        if (parsed is None) != (span is None):
            raise SystemExit(
                "--unescape-values: a THE-VALUE attribute is present "
                "on only one side of the parsed/raw pairing; refusing "
                "an unguarded rewrite")
        if parsed is None or span is None:
            continue
        start, end = span
        raw = text[start:end]
        if _xml_unescape_attr(raw) != parsed:
            raise SystemExit(
                "--unescape-values: a THE-VALUE attribute's raw text "
                "does not match its parsed value; refusing an "
                "unguarded rewrite")
        decoded, n, c = decode_escapes(raw)
        if n:
            sequences += n
            values += 1
        if c:
            collapsed += c
            collapsed_values += 1
        if decoded != raw:
            edits.append((start, end, decoded))
    if not edits:
        return text, sequences, values, collapsed, collapsed_values
    out: list[str] = []
    pos = 0
    for start, end, replacement in edits:
        out.append(text[pos:start])
        out.append(replacement)
        pos = end
    out.append(text[pos:])
    return "".join(out), sequences, values, collapsed, collapsed_values


REQIF_COMMON_URI = "http://www.prostep.org/reqif"


def find_conversation(text: str) -> tuple[str | None, tuple[int, int] | None]:
    """Find the EXCHANGE-CONVERSATION identifier a ReqIF file carries.

    Namespace-URI-aware: the element is matched by expanded name in
    the parsed tree, so any prefix bound to the reqif-common URI
    (or a default namespace) is recognised. Returns (identifier,
    span): span is the raw-text span of the identifier's value, for
    the alignment rewrite, located through the file's own spelling
    of the element names; (value, None) if the value cannot be
    located in the raw text; (None, None) if the file carries no
    conversation element.
    """
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None, None
    conv = None
    for el in root.iter():
        if el.tag == f"{{{REQIF_COMMON_URI}}}EXCHANGE-CONVERSATION":
            conv = el
            break
    if conv is None:
        return None, None
    ident = conv.find(f"{{{REQIF_COMMON_URI}}}IDENTIFIER")
    if ident is None or ident.text is None or not ident.text.strip():
        return None, None
    value = ident.text.strip()
    conv_m = re.search(r"<(?:[A-Za-z_][\w.\-]*:)?EXCHANGE-CONVERSATION\b", text)
    if conv_m is None:
        return value, None
    id_m = re.search(
        r"<(?:[A-Za-z_][\w.\-]*:)?IDENTIFIER>\s*" + re.escape(value),
        text[conv_m.start():],
    )
    if id_m is None:
        return value, None
    vstart = conv_m.start() + id_m.end() - len(value)
    return value, (vstart, vstart + len(value))


def refuse_old_scheme_mids(state: dict, source: str) -> None:
    """Refuse a state file the shared guard rejects: scheme-v1
    MIDs in any MID-bearing location, or recorded MIDs that do not
    match their deterministic derivation. This tool writes the
    state back, so it must never carry a bad state forward.
    Delegates to strictdoc_mid_guard.refuse_bad_state."""
    refuse_bad_state(state, source)


def ensure_conversation(text: str, state_path: Path) -> tuple[str, str]:
    """Return (new_text, action). Mints/adopts/persists the ID in state."""
    state = json.loads(state_path.read_text(encoding="utf-8"))
    refuse_old_scheme_mids(state, f"state file {state_path}")
    recorded = (state.get("conversation") or {}).get("id")
    in_file, span = find_conversation(text)

    if recorded is None and in_file is not None:
        state["conversation"] = {"id": in_file}
        state_path.write_text(
            json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return text, f"adopted conversation ID from file: {in_file}"
    if recorded is None:
        recorded = "_" + str(uuid.uuid4())
        state["conversation"] = {"id": recorded}
        state_path.write_text(
            json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        action = f"minted conversation ID: {recorded}"
    elif in_file == recorded:
        return text, f"conversation ID already present: {recorded}"
    elif in_file is not None:
        action = (f"conversation ID in file ({in_file}) differs from state; "
                  f"aligned to state: {recorded}")
    else:
        action = f"inserted conversation ID: {recorded}"

    if in_file is not None:
        if span is None:
            raise SystemExit(
                "conversation element found but its identifier could not "
                "be located in the raw text; refusing an unguarded rewrite"
            )
        start, end = span
        return text[:start] + recorded + text[end:], action
    extensions_m = re.search(r"</(?:[A-Za-z_][\w.\-]*:)?TOOL-EXTENSIONS\s*>", text)
    if extensions_m:
        return (text[:extensions_m.start()]
                + CONVERSATION_INNER.format(cid=recorded)
                + "  " + text[extensions_m.start():]), action
    # Fresh insertion: the ReqIF schema fixes the root child order as
    # THE-HEADER, CORE-CONTENT, TOOL-EXTENSIONS?, so the new block
    # goes AFTER </CORE-CONTENT> (Codex WP3 review, High: anchoring
    # on </THE-HEADER> put it before CORE-CONTENT and added a schema
    # error to every fresh injection).
    core_m = re.search(r"</(?:[A-Za-z_][\w.\-]*:)?CORE-CONTENT\s*>", text)
    if not core_m:
        raise SystemExit("no </CORE-CONTENT> anchor for TOOL-EXTENSIONS insertion")
    return (text[:core_m.end()] + "\n"
            + CONVERSATION_BLOCK.format(cid=recorded)
            + text[core_m.end():]), action


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stabilise-ids", action="store_true",
                        help="deterministically stabilise SpecRelation and "
                             "SpecObjectType IDENTIFIERs (attribute-definition "
                             "IDs follow as a side effect)")
    parser.add_argument("--conversation", action="store_true",
                        help="ensure the EXCHANGE-CONVERSATION tool extension")
    parser.add_argument("--unescape-values", action="store_true",
                        help="decode the stock exporter's Python-style "
                             "unicode escapes in string attribute values "
                             "back to real characters (F-T4-1)")
    parser.add_argument("--state", help="extension state file (required with --conversation)")
    parser.add_argument("--out", required=True, help="output .reqif path")
    parser.add_argument("input", help="input .reqif file (never modified)")
    args = parser.parse_args()

    if not args.stabilise_ids and not args.conversation \
            and not args.unescape_values:
        print("no post-processing operations selected; this step is opt-in "
              "(--stabilise-ids, --conversation and/or "
              "--unescape-values). Nothing written.")
        return 2
    if args.conversation and not args.state:
        parser.error("--conversation requires --state (the ID is held in state)")

    in_path = Path(args.input)
    # Byte-exact I/O (fix package 28): the file is read and
    # written as UTF-8 bytes with no newline translation, so
    # every byte outside the operations' edits — including the
    # CR of a CRLF line ending — survives exactly. Text-mode I/O
    # (Path.read_text / write_text) applies universal-newline
    # translation on read and os.linesep translation on write;
    # on CRLF input it silently dropped every CR in the file,
    # breaking the byte-preservation invariant outside the
    # edited values (fix package 27 confirmation review, §2).
    text = in_path.read_bytes().decode("utf-8")
    actions: list[str] = []

    if args.stabilise_ids:
        root = ET.fromstring(text)
        text, n_rel = stabilise_relations(text, root)
        text, n_type = stabilise_types(text, root)
        actions.append(f"stabilised SpecRelation IDENTIFIERs: {n_rel}")
        actions.append(f"stabilised SpecObjectType IDENTIFIERs: {n_type}")
    if args.conversation:
        text, action = ensure_conversation(text, Path(args.state))
        actions.append(action)
    if args.unescape_values:
        text, n_seq, n_val, n_col, n_col_val = unescape_values(text)
        actions.append(
            f"un-escaped unicode escape sequences in THE-VALUE "
            f"attribute values: {n_seq} sequence(s) decoded in "
            f"{n_val} value(s)")
        if n_col:
            actions.append(
                f"collapsed doubled backslashes to literal "
                f"backslashes in THE-VALUE attribute values: "
                f"{n_col} backslash(es) in {n_col_val} value(s)")

    Path(args.out).write_bytes(text.encode("utf-8"))
    print(f"post-processed: {in_path} -> {args.out}")
    for action in actions:
        print(f"  {action}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
