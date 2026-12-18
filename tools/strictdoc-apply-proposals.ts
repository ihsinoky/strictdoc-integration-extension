// strictdoc-apply-proposals.ts — plugin command entrypoint (strictdoc plugin).
//
// Thin Bun entrypoint over the plugin's deterministic Python tool
// (strictdoc_apply_proposals.py). Applies a refinement proposals file
// to the element data. In the packaged flow this runs only inside the
// SDoc generation stage, on proposals the human approved at the
// refinement stage's gate; see strictdoc_generate.py's sibling tool
// header and the stage files for the gate design. Passes argv, stdio
// and the exit code straight through.
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

export function main(argv: string[]): void {
  const result = spawnSync(
    "python3",
    [join(HERE, "strictdoc_apply_proposals.py"), ...argv],
    { stdio: "inherit" },
  );
  if (result.error) {
    process.stderr.write(
      `strictdoc-apply-proposals: failed to start python3: ${result.error.message}\n`,
    );
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}

if (import.meta.main) main(process.argv.slice(2));
