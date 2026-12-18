// aidlc-sensor-strictdoc-refinement.ts — ADVISORY refinement
// cross-consistency sensor (strictdoc plugin).
//
// Reads strictdoc-refinement-check.json, written by
// strictdoc_verify_refinement.py inside strictdoc-verify: the
// proposals <-> generated SDoc <-> state file cross-check (child
// content byte-equal to the approved proposals, state splits equal
// to the proposals, MIDs unique and equal between SDoc and state).
// It also surfaces the GC-L4 follow-ups — refinement children that
// nothing traces to yet — as findings, so a refinement run never
// presents freshly opened trace work as completed traceability
// (proposal section 5(c): no silent unfulfilled states). ADVISORY.
//
// Malformed-report discipline (fix package 6): a report that is
// not a JSON object carrying BOTH required lists ('failures',
// 'followups') as lists of strings is reported as a NON-PASS with
// a finding naming the malformation -- never defaulted to empty
// lists, which made a bare {} (or a rejected child report the
// wrapper has since replaced) read as a silent pass.
import { existsSync, readFileSync } from "node:fs";

const errorMessage = (e: unknown): string =>
  e instanceof Error ? e.message : String(e);

interface Result {
  pass: boolean;
  findings_count: number;
  failures: string[];
  followups: string[];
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
  process.stderr.write(`aidlc-sensor-strictdoc-refinement: ${msg}\n`);
  process.exit(1);
}

// Pass-through when the sensor fired on a write it doesn't own.
function passThrough(): never {
  const result: Result = {
    pass: true,
    findings_count: 0,
    failures: [],
    followups: [],
  };
  process.stdout.write(`${JSON.stringify(result)}\n`);
  process.exit(0);
}

export function main(argv: string[]): void {
  const flags = parseFlags(argv);
  if (!flags.outputPath) fail("--output-path is required");
  if (!flags.outputPath.endsWith("strictdoc-refinement-check.json")) {
    passThrough();
  }
  if (!existsSync(flags.outputPath)) passThrough();

  let parsed: unknown;
  try {
    parsed = JSON.parse(readFileSync(flags.outputPath, "utf-8"));
  } catch (err) {
    fail(
      `failed to parse refinement check JSON ${flags.outputPath}: ${errorMessage(err)}`,
    );
  }

  const malformed = (why: string): never => {
    const result: Result = {
      pass: false,
      findings_count: 1,
      failures: [
        `malformed refinement check report ${flags.outputPath}: ${why}`,
      ],
      followups: [],
    };
    process.stdout.write(`${JSON.stringify(result)}\n`);
    process.exit(0);
  };

  const isStringList = (v: unknown): v is string[] =>
    Array.isArray(v) && v.every((x) => typeof x === "string");
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    malformed("top level is not a JSON object");
  }
  const rec = parsed as { failures?: unknown; followups?: unknown };
  if (!isStringList(rec.failures)) {
    malformed("'failures' is missing or not a list of strings");
  }
  if (!isStringList(rec.followups)) {
    malformed("'followups' is missing or not a list of strings");
  }

  const failures = rec.failures as string[];
  const followups = rec.followups as string[];
  const result: Result = {
    pass: failures.length === 0 && followups.length === 0,
    findings_count: failures.length + followups.length,
    failures,
    followups,
  };
  process.stdout.write(`${JSON.stringify(result)}\n`);
}

if (import.meta.main) main(process.argv.slice(2));
