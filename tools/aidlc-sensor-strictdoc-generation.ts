// aidlc-sensor-strictdoc-generation.ts — ADVISORY generation sensor
// (strictdoc plugin).
//
// Reads strictdoc-generation-check.json, written by strictdoc-verify
// after SDoc generation and ReqIF export. This is the phase-gate
// reporter of proposal section 5(c) decision B: it FAILS (advisory)
// whenever the trace state has unfulfilled items — GAP, DANGLING or
// ORPHAN findings from cross-stage aggregation — or any integrity
// failure from the deterministic verifiers, and it names every such
// item. Nothing unfulfilled is silently passed. ADVISORY: the
// framework has no blocking sensor severity; the human gate decides.
//
// Malformed-report discipline (fix package 6): a report that is
// not a JSON object carrying BOTH required lists
// ('integrity_failures', 'unfulfilled') is reported as a NON-PASS
// with a finding naming the malformation -- never defaulted to
// empty lists, which made a bare {} read as a silent pass (the
// same default-to-pass pattern the refinement sensor had).
import { existsSync, readFileSync } from "node:fs";

const errorMessage = (e: unknown): string =>
  e instanceof Error ? e.message : String(e);

interface Result {
  pass: boolean;
  findings_count: number;
  unfulfilled: string[];
  integrity_failures: string[];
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
  process.stderr.write(`aidlc-sensor-strictdoc-generation: ${msg}\n`);
  process.exit(1);
}

// Pass-through when the sensor fired on a write it doesn't own.
function passThrough(): never {
  const result: Result = {
    pass: true,
    findings_count: 0,
    unfulfilled: [],
    integrity_failures: [],
  };
  process.stdout.write(`${JSON.stringify(result)}\n`);
  process.exit(0);
}

export function main(argv: string[]): void {
  const flags = parseFlags(argv);
  if (!flags.outputPath) fail("--output-path is required");
  if (!flags.outputPath.endsWith("strictdoc-generation-check.json")) {
    passThrough();
  }
  if (!existsSync(flags.outputPath)) passThrough();

  let parsed: unknown;
  try {
    parsed = JSON.parse(readFileSync(flags.outputPath, "utf-8"));
  } catch (err) {
    fail(
      `failed to parse generation check JSON ${flags.outputPath}: ${errorMessage(err)}`,
    );
  }

  const malformed = (why: string): never => {
    const result: Result = {
      pass: false,
      findings_count: 1,
      unfulfilled: [],
      integrity_failures: [
        `malformed generation check report ${flags.outputPath}: ${why}`,
      ],
    };
    process.stdout.write(`${JSON.stringify(result)}\n`);
    process.exit(0);
  };

  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    malformed("top level is not a JSON object");
  }
  const rec = parsed as {
    integrity_failures?: unknown;
    unfulfilled?: unknown;
  };
  if (
    !Array.isArray(rec.integrity_failures) ||
    !rec.integrity_failures.every((f) => typeof f === "string")
  ) {
    malformed("'integrity_failures' is missing or not a list of strings");
  }
  if (!Array.isArray(rec.unfulfilled)) {
    malformed("'unfulfilled' is missing or not a list");
  }

  const integrity_failures = rec.integrity_failures as string[];
  const unfulfilled = (
    rec.unfulfilled as Array<{
      kind?: string;
      segment?: string;
      detail?: string;
    } | null>
  ).map((f) =>
    f && typeof f === "object"
      ? `[${f.kind ?? "?"}] (${f.segment ?? "?"}) ${f.detail ?? ""}`
      : "[?] (?) malformed unfulfilled entry",
  );
  const result: Result = {
    pass: integrity_failures.length === 0 && unfulfilled.length === 0,
    findings_count: integrity_failures.length + unfulfilled.length,
    unfulfilled,
    integrity_failures,
  };
  process.stdout.write(`${JSON.stringify(result)}\n`);
}

if (import.meta.main) main(process.argv.slice(2));
