// strictdoc-verify.ts — plugin command entrypoint (strictdoc plugin).
//
// Thin Bun entrypoint over strictdoc_verify_all.py, which runs the
// ported deterministic verifiers (SDoc structure, cross-stage
// aggregation, ReqIF, refinement cross-consistency) and writes the
// check files the strictdoc-generation and strictdoc-refinement
// sensors read. Passes argv, stdio and the exit code straight through.
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

export function main(argv: string[]): void {
  const result = spawnSync(
    "python3",
    [join(HERE, "strictdoc_verify_all.py"), ...argv],
    { stdio: "inherit" },
  );
  if (result.error) {
    process.stderr.write(
      `strictdoc-verify: failed to start python3: ${result.error.message}\n`,
    );
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}

if (import.meta.main) main(process.argv.slice(2));
