// strictdoc-generate.ts — plugin command entrypoint (strictdoc plugin).
//
// Thin Bun entrypoint over the plugin's deterministic Python tool
// (strictdoc_generate.py). The Python tools are the verified spike/WP1
// machinery, ported with unchanged behaviour; they are standard-library
// only. The extension's runtime prerequisite is Python 3 with StrictDoc
// pinned (see strictdoc-integration-extension-doctor.ts): StrictDoc itself is a Python tool,
// so this .ts boundary spawns python3 on the sibling script and passes
// argv, stdio and the exit code straight through.
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

export function main(argv: string[]): void {
  const result = spawnSync("python3", [join(HERE, "strictdoc_generate.py"), ...argv], {
    stdio: "inherit",
  });
  if (result.error) {
    process.stderr.write(
      `strictdoc-generate: failed to start python3: ${result.error.message}\n`,
    );
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}

if (import.meta.main) main(process.argv.slice(2));
