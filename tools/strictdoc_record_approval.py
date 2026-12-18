#!/usr/bin/env python3
"""Record a human approval of a refinement proposals file.

This tool is run by the refinement stage's approval step, at the
moment the human approves the proposals at the stage gate (Codex
WP2 review, High finding: application must be bound to the proposal
bytes the human approved). It writes an approval record:

    {
      "format": "strictdoc-approval/1",
      "proposals_file": "strictdoc-proposals.json",
      "proposals_sha256": "<sha256 of the proposals file's raw bytes>",
      "intent": "<intent identifier>",
      "scope": "strictdoc-integration-extension-traceability",
      "approver": "<identity of the approving human>",
      "approved_at": "<ISO 8601 UTC>",
      "decisions": {"split": n, "no_split": n, ...},
      "proposed_splits": [{"parent": ..., "children": [...]}, ...],
      "elements_sha256": "<informational>",
      "state_sha256": "<informational; null if no state file>"
    }

The enforced binding is the proposals hash plus intent and scope:
strictdoc_apply_proposals.py recomputes the hash at apply time and
refuses on any mismatch. The elements/state hashes are recorded as
context for humans reading the record; they are NOT enforced,
because the working elements file legitimately gains carried
established parts between approval and generation (see the apply
tool's fresh-slice carry).

An approval record authorises exactly one apply run. The apply tool
stamps the record `consumed` on success, and a consumed record is
refused thereafter. This tool therefore refuses to overwrite an
existing unconsumed record at the output path: a fresh approval is
a deliberate act, and silently replacing a live record would break
the binding. Overwriting a consumed record is allowed.

Trust boundary (stated plainly): the record is a plain JSON file.
Anyone with write access to the record dir can forge one with this
tool or a text editor. The binding ties the *pipeline* to the gate
-- the apply command cannot be run, accidentally or casually,
without a record that names the exact approved bytes -- it is not
a signature scheme and does not try to be one.

Usage: strictdoc_record_approval.py --elements ELEMENTS.json
       --state STATE.json --intent INTENT --scope SCOPE
       --approver IDENTITY --out RECORD.json [proposals.json]
Exit code 0 = record written, 1 = failure (nothing written).
Standard library only.
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from strictdoc_mid_guard import guard_message

FORMAT = "strictdoc-approval/1"
ACTIONS = ("split", "no_split", "flag", "already_refined")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("proposals", help="proposals JSON the human approved")
    parser.add_argument("--elements", required=True,
                        help="element data JSON the proposals were made against")
    parser.add_argument("--state", help="MID/split state file (JSON), if one exists")
    parser.add_argument("--intent", required=True,
                        help="identifier of the intent this approval belongs to")
    parser.add_argument("--scope", required=True,
                        help="scope the approval belongs to (e.g. strictdoc-integration-extension-traceability)")
    parser.add_argument("--approver", required=True,
                        help="identity of the human who approved at the gate")
    parser.add_argument("--out", required=True, help="approval record JSON to write")
    args = parser.parse_args()

    proposals_path = Path(args.proposals)
    elements_path = Path(args.elements)
    out_path = Path(args.out)

    if out_path.exists():
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = None
        if not (isinstance(existing, dict) and "consumed" in existing):
            print(f"FAIL: {out_path} already holds an unconsumed approval "
                  "record; refusing to overwrite it. A new approval after "
                  "requested changes is a new stage run — remove the old "
                  "record deliberately, or write the new record elsewhere.")
            return 1

    proposals_bytes = proposals_path.read_bytes()
    try:
        proposals = json.loads(proposals_bytes)
    except json.JSONDecodeError as exc:
        print(f"FAIL: proposals file is not valid JSON: {exc}")
        return 1
    decisions = proposals.get("decisions")
    if not isinstance(decisions, list):
        print("FAIL: proposals have no decisions list; nothing to approve")
        return 1
    if not elements_path.exists():
        print(f"FAIL: elements file {elements_path} does not exist")
        return 1

    # The state file is an input to this command (its hash is
    # recorded) and an approval must never be recorded against a
    # state the pipeline itself would refuse: run the shared guard
    # (scheme + derivation) before anything is written.
    if args.state and Path(args.state).exists():
        try:
            state_data = json.loads(Path(args.state).read_bytes())
        except json.JSONDecodeError as exc:
            print(f"FAIL: state file {args.state} is not valid JSON: {exc}")
            return 1
        message = guard_message(state_data)
        if message:
            print(f"FAIL: {message}")
            return 1

    record = {
        "format": FORMAT,
        "proposals_file": proposals_path.name,
        "proposals_sha256": sha256_bytes(proposals_bytes),
        "intent": args.intent,
        "scope": args.scope,
        "approver": args.approver,
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "decisions": {
            action: sum(1 for d in decisions if d.get("action") == action)
            for action in ACTIONS
        },
        "proposed_splits": [
            {"parent": d["parent"], "children": [p["uid"] for p in d["parts"]]}
            for d in decisions
            if d.get("action") == "split" and d.get("parts")
        ],
        "elements_sha256": sha256_bytes(elements_path.read_bytes()),
        "state_sha256": (
            sha256_bytes(Path(args.state).read_bytes())
            if args.state and Path(args.state).exists() else None
        ),
    }
    out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"approval recorded: {out_path}")
    print(f"  proposals sha256: {record['proposals_sha256']}")
    print(f"  intent={args.intent} scope={args.scope} approver={args.approver}")
    print(f"  decisions: {record['decisions']}, "
          f"{len(record['proposed_splits'])} proposed split(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
