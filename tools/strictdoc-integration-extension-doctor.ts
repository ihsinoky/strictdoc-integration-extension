// strictdoc-integration-extension-doctor.ts — doctor check for the
// strictdoc-integration-extension plugin.
//
// Read-only. Verifies the composed install carries the plugin's
// tools, sensors, scope and agent, and that the runtime prerequisite
// is present: python3 with StrictDoc at the pinned version (0.32.2 —
// originally pinned at 0.31.0, the version the spike and WP1
// verified; re-pinned at fix package 31 under the version-follow
// policy after the 0.32.2 evaluation re-verified every depended-on
// surface identical. StrictDoc is 0.x/alpha, so the pin is part of
// the design, proposal section 3.3). Emits the
// plugin doctor JSON contract on stdout and nothing else.
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { delimiter, join, resolve } from "node:path";

const PINNED_STRICTDOC = "0.32.2";

const projectDir = process.env.AIDLC_PROJECT_DIR ?? process.cwd();
const harnessDir = process.env.AIDLC_HARNESS_DIR ?? ".claude";
const harnessRoot = join(projectDir, harnessDir);
const entry = harnessDir === ".codex" ? "$aidlc" : "/aidlc";
const syncFix = `Run \`${entry} plugin sync\` (or re-run the plugin's \`hooks/compose.ts\`).`;

interface Check {
  pass: boolean;
  label: string;
  fix: string;
  severity: "error" | "advisory";
}

function installed(relativePath: string, severity: "error" | "advisory"): Check {
  return {
    pass: existsSync(join(harnessRoot, relativePath)),
    label: `${relativePath} installed`,
    fix: syncFix,
    severity,
  };
}

const checks: Check[] = [
  installed("tools/strictdoc_generate.py", "error"),
  installed("tools/strictdoc_apply_proposals.py", "error"),
  installed("tools/aidlc_grammar.sgra", "error"),
  installed("tools/aidlc-sensor-strictdoc-generation.ts", "error"),
  installed("tools/aidlc-sensor-strictdoc-proposals.ts", "error"),
  installed("tools/aidlc-sensor-strictdoc-refinement.ts", "error"),
  installed("sensors/aidlc-strictdoc-generation.md", "error"),
  installed("sensors/aidlc-strictdoc-proposals.md", "error"),
  installed("sensors/aidlc-strictdoc-refinement.md", "error"),
  installed("scopes/strictdoc-integration-extension-traceability.md", "advisory"),
  installed("agents/strictdoc-integration-extension-refinement-agent.md", "advisory"),
];

const probe = spawnSync(
  "python3",
  [
    "-c",
    "import importlib.metadata; print(importlib.metadata.version('strictdoc'))",
  ],
  { encoding: "utf-8" },
);
const foundVersion = probe.status === 0 ? (probe.stdout ?? "").trim() : "";
checks.push({
  pass: foundVersion !== "",
  label:
    foundVersion !== ""
      ? `python3 with StrictDoc ${foundVersion} available`
      : "python3 with StrictDoc available",
  fix: `Install the pinned StrictDoc: \`python3 -m pip install strictdoc==${PINNED_STRICTDOC}\`.`,
  severity: "error",
});
if (foundVersion !== "" && foundVersion !== PINNED_STRICTDOC) {
  checks.push({
    pass: false,
    label: `StrictDoc version is ${foundVersion}, plugin is verified against ${PINNED_STRICTDOC}`,
    fix: `Install the pinned version (\`python3 -m pip install strictdoc==${PINNED_STRICTDOC}\`), or re-verify the plugin against ${foundVersion} before relying on its output.`,
    severity: "advisory",
  });
}

// Advisory (fix package 21): the stage texts export by invoking the
// `strictdoc` CLI directly, and a resolvable Python package does not
// put that binary on the session PATH — in a dogfooding trial
// (T-F7) the first export failed with "command not found" for
// exactly this reason. Report it as an advisory only: the export
// step names the failure when it happens, and a runner may
// legitimately resolve the binary per session. Resolution order:
// STRICTDOC_BIN, PATH, project-local virtualenvs.
//
// Probe discipline (fix package 22): EVERY candidate is probed the
// same way — it must actually execute and its `--version` output
// must report the pinned version. Fix package 21 accepted env and
// virtualenv candidates by file existence (a non-executable file
// passed) and checked the PATH probe's exit status while
// discarding the version it printed (a 0.30.0 stand-in passed).
// A failed probe now continues the search to the next candidate;
// the advisory fires only when no candidate passes the probe.
//
// Exact version match (fix package 23): fix package 22 matched the
// pinned string as a substring with digit/dot boundaries, so a
// binary reporting `0.31.0-rc.1` passed on every route (the hyphen
// is a boundary), and one printing `StrictDoc 0.30.0 (project
// expects 0.31.0)` passed on the parenthetical mention. The probe
// now parses the version tokens out of the output and requires one
// to be EXACTLY the pinned string: prerelease- or build-suffixed
// tokens, and tokens glued to other characters, never count.
//
// PATH enumeration (fix package 23): the PATH route used to probe
// the bare name once, so the shell's first PATH hit shadowed every
// later entry — an executable 0.30.0 earlier on PATH hid a real
// 0.31.0 behind it. The route now enumerates every `strictdoc`
// entry across the PATH directories in order and probes each one;
// the first candidate that passes wins.
//
// Reported version, not pin presence (fix package 24): fix
// package 23 required an exact pin token SOMEWHERE in the
// combined stdout+stderr, which proves presence, not identity —
// a candidate reporting `0.31.0-rc.1` and mentioning the stable
// pin as a separate token (`stable release 0.31.0 recommended`)
// passed on every route. The probe now identifies the
// candidate's REPORTED version: the first version-shaped token
// of the `--version` STDOUT, and requires it to be exactly the
// pin. Mentions elsewhere in the output, and anything printed
// only on stderr, no longer count.
//
// Relative PATH entries (fix package 24): the enumeration
// skipped empty entries outright, and `join(".", "strictdoc")`
// collapses to the bare name, whose spawn re-resolves through
// PATH and hits the first entry again — so a `.` or empty entry
// (both of which mean the process working directory in POSIX)
// never actually probed the working directory's binary. Every
// relative entry is now resolved against the working directory
// to an absolute candidate path before probing, in PATH order
// like every other entry.
// Combined suffixes (fix package 25): fix package 24's
// version-shaped pattern allowed at most ONE suffix, so it
// could not span a token carrying BOTH a prerelease and build
// metadata: `0.31.0-rc.1+local` matched nothing, the scan
// moved on, and a later clean `0.31.0` mention was picked as
// the reported version — the false pass returned whenever the
// reported RC carried build metadata. A word now counts as a
// version only when it FULLY matches the Semantic Versioning
// 2.0.0 grammar (core X.Y.Z, optional prerelease `-...`,
// optional build `+...`, both suffixes together allowed);
// the reported version is the first such word of the stdout,
// and it must equal the pin exactly — so `0.31.0-rc.1+local`
// and `0.31.0+local` are reported versions in their own right
// and are rejected, while words that do not fully match the
// grammar (e.g. `0.31.0)` glued to a parenthesis) are still
// skipped, never matched partially.
const SEMVER_RE =
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$/;
function reportedVersion(stdout: string): string | null {
  for (const token of stdout.split(/\s+/)) {
    if (SEMVER_RE.test(token)) return token;
  }
  return null;
}
function probeStrictdocBinary(candidate: string): boolean {
  const result = spawnSync(candidate, ["--version"], {
    encoding: "utf-8",
  });
  if (result.error || result.status !== 0) return false;
  return reportedVersion(result.stdout ?? "") === PINNED_STRICTDOC;
}
function pathCandidates(): string[] {
  const candidates: string[] = [];
  for (const dir of (process.env.PATH ?? "").split(delimiter)) {
    // An empty entry and "." both denote the process working
    // directory; resolve() maps them (and any other relative
    // entry) onto it, and leaves absolute entries unchanged.
    candidates.push(join(resolve(process.cwd(), dir), "strictdoc"));
  }
  return candidates;
}
function resolvableStrictdocBinary(): string | null {
  const fromEnv = process.env.STRICTDOC_BIN;
  if (fromEnv && probeStrictdocBinary(fromEnv)) {
    return `STRICTDOC_BIN (${fromEnv})`;
  }
  for (const candidate of pathCandidates()) {
    if (probeStrictdocBinary(candidate)) return "PATH";
  }
  for (const rel of [".venv/bin/strictdoc", "venv/bin/strictdoc"]) {
    if (probeStrictdocBinary(join(projectDir, rel))) return rel;
  }
  return null;
}
const binarySource = resolvableStrictdocBinary();
checks.push({
  pass: binarySource !== null,
  label:
    binarySource !== null
      ? `strictdoc CLI binary resolvable via ${binarySource}`
      : "strictdoc CLI binary resolvable (STRICTDOC_BIN, PATH, or project .venv)",
  fix: `No pinned StrictDoc binary is resolvable: set STRICTDOC_BIN to the pinned ${PINNED_STRICTDOC} binary, or install StrictDoc ${PINNED_STRICTDOC} into the project virtualenv / onto PATH — the generation stages call \`strictdoc export\` directly and fail with "command not found" otherwise.`,
  severity: "advisory",
});

process.stdout.write(`${JSON.stringify({ checks })}\n`);
