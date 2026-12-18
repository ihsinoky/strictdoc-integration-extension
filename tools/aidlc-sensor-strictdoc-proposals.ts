// aidlc-sensor-strictdoc-proposals.ts — ADVISORY proposals gate sensor
// (strictdoc plugin).
//
// Reads strictdoc-proposals-check.json, the verdict the refinement
// stage's deterministic validation (strictdoc-validate-proposals,
// i.e. strictdoc_apply_proposals.py --dry-run) writes beside the
// proposals file. Reports whether the proposals are mechanically
// valid: one decision per element, derivation-shaped child UIDs, no
// agent-assigned MIDs, no contradiction with established splits.
// The semantic decision — approve the proposed splits or not — is
// the human's at the stage gate; this sensor only guarantees the
// proposals are well-formed enough to be adjudicated. ADVISORY.
//
// Malformed-report discipline (fix package 6): a report that is
// not a JSON object carrying a boolean 'valid' and an 'errors'
// list of strings is reported as a NON-PASS with the malformation
// named in invalid_items -- the fields are never defaulted into
// existence (a {} previously produced pass:false only by accident
// of the 'valid' comparison, with zero findings recorded).
import { existsSync, readFileSync } from "node:fs";

const errorMessage = (e: unknown): string =>
  e instanceof Error ? e.message : String(e);

interface Result {
  pass: boolean;
  findings_count: number;
  invalid_items: string[];
  proposed_splits: string[];
  flagged: string[];
}

interface Flags {
  stage?: string;
  outputPath?: string;
}

function parseFlags(argv: string[]): Flags {
  const out: Flags = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--stage") out.stage = argv[++i];
    else if (argv[i] === "--output-path") out.outputPath = argv[++i];
  }
  return out;
}

function fail(msg: string): never {
  process.stderr.write(`aidlc-sensor-strictdoc-proposals: ${msg}\n`);
  process.exit(1);
}

// Pass-through when the sensor fired on a write it doesn't own (the
// dispatcher fires on EVERY write under the record dir, not just this
// sensor's JSON).
function passThrough(): never {
  const result: Result = {
    pass: true,
    findings_count: 0,
    invalid_items: [],
    proposed_splits: [],
    flagged: [],
  };
  process.stdout.write(`${JSON.stringify(result)}\n`);
  process.exit(0);
}

export function main(argv: string[]): void {
  const flags = parseFlags(argv);
  if (!flags.outputPath) fail("--output-path is required");
  if (!flags.outputPath.endsWith("strictdoc-proposals-check.json")) {
    passThrough();
  }
  if (!existsSync(flags.outputPath)) passThrough();

  let parsed: unknown;
  try {
    parsed = JSON.parse(readFileSync(flags.outputPath, "utf-8"));
  } catch (err) {
    fail(
      `failed to parse proposals check JSON ${flags.outputPath}: ${errorMessage(err)}`,
    );
  }

  const malformed = (why: string): never => {
    const result: Result = {
      pass: false,
      findings_count: 1,
      invalid_items: [
        `malformed proposals check report ${flags.outputPath}: ${why}`,
      ],
      proposed_splits: [],
      flagged: [],
    };
    process.stdout.write(`${JSON.stringify(result)}\n`);
    process.exit(0);
  };

  const isStringList = (v: unknown): v is string[] =>
    Array.isArray(v) && v.every((x) => typeof x === "string");
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    malformed("top level is not a JSON object");
  }
  const rec = parsed as {
    valid?: unknown;
    errors?: unknown;
    proposed_splits?: unknown;
    flagged?: unknown;
  };
  if (typeof rec.valid !== "boolean") {
    malformed("'valid' is missing or not a boolean");
  }
  if (!isStringList(rec.errors)) {
    malformed("'errors' is missing or not a list of strings");
  }
  if (rec.proposed_splits !== undefined && !Array.isArray(rec.proposed_splits)) {
    malformed("'proposed_splits' is present but not a list");
  }
  if (rec.flagged !== undefined && !isStringList(rec.flagged)) {
    malformed("'flagged' is present but not a list of strings");
  }

  const invalid_items = rec.errors as string[];
  const result: Result = {
    pass: rec.valid === true && invalid_items.length === 0,
    findings_count: invalid_items.length,
    invalid_items,
    proposed_splits: ((rec.proposed_splits as Array<{ parent?: string } | null>) ?? [])
      .map((s) => (s && typeof s === "object" ? s.parent ?? "" : ""))
      .filter((s) => s !== ""),
    flagged: (rec.flagged as string[] | undefined) ?? [],
  };
  process.stdout.write(`${JSON.stringify(result)}\n`);
}

if (import.meta.main) main(process.argv.slice(2));
