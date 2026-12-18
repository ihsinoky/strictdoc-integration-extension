// strictdoc-validate-proposals.ts — plugin command entrypoint (strictdoc plugin).
//
// Read-only validation mode of strictdoc_apply_proposals.py (--dry-run
// injected here): the deterministic half of the refinement stage's
// approval gate. Validates a proposals file against the element data
// and the state file, and writes the verdict JSON the
// strictdoc-proposals sensor reads. Never writes element data.
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

export function main(argv: string[]): void {
  const result = spawnSync(
    "python3",
    [join(HERE, "strictdoc_apply_proposals.py"), "--dry-run", ...argv],
    { stdio: "inherit" },
  );
  if (result.error) {
    process.stderr.write(
      `strictdoc-validate-proposals: failed to start python3: ${result.error.message}\n`,
    );
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}

if (import.meta.main) main(process.argv.slice(2));
