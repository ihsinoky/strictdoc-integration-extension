// strictdoc-record-approval.ts — plugin command entrypoint (strictdoc plugin).
//
// Thin Bun entrypoint over the plugin's deterministic Python tool
// (strictdoc_record_approval.py). Run by the refinement stage's
// approval step at the moment the human approves the proposals: it
// writes the approval record (proposal-file hash, intent, scope,
// approver, timestamp) that strictdoc-apply-proposals requires
// before it will apply anything. Passes argv, stdio and the exit
// code straight through.
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

export function main(argv: string[]): void {
  const result = spawnSync(
    "python3",
    [join(HERE, "strictdoc_record_approval.py"), ...argv],
    { stdio: "inherit" },
  );
  if (result.error) {
    process.stderr.write(
      `strictdoc-record-approval: failed to start python3: ${result.error.message}\n`,
    );
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}

if (import.meta.main) main(process.argv.slice(2));
