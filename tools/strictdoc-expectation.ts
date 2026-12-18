// strictdoc-expectation.ts — plugin command entrypoint.
//
// Thin Bun entrypoint over strictdoc_expectation.py, which derives
// the verification expectation (strictdoc-expectation.json) from a
// run's inputs only (element data, approved proposals, traceability
// segments, stage-units declaration) — never from generated output.
// The derived file is baselined (frozen) into the intent on first
// generation; see the stage texts and the plugin README. Passes
// argv, stdio and the exit code straight through.
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

export function main(argv: string[]): void {
  const result = spawnSync(
    "python3",
    [join(HERE, "strictdoc_expectation.py"), ...argv],
    { stdio: "inherit" },
  );
  if (result.error) {
    process.stderr.write(
      `strictdoc-expectation: failed to start python3: ${result.error.message}\n`,
    );
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}

if (import.meta.main) main(process.argv.slice(2));
