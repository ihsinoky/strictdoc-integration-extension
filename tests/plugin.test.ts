/**
 * Self-contained content tests for the strictdoc-integration-extension plugin package.
 *
 * Checks the invariants the framework validator enforces (manifest
 * name == plugin root directory, no reserved prefix) plus the
 * packaging decisions of record: the shipped criteria carry rules
 * only (no WP1 worked answers), the blind fixture carries no outcome
 * labels, every referenced file exists, and sensor ids line up
 * between stage frontmatter, manifests and scripts.
 *
 * Run: bun test tests/plugin.test.ts   (from the plugin root)
 * With AIDLC_TOOLS_DIR set to a copied AIDLC tools bundle, also runs
 * the official plugin validator.
 */
import { describe, expect, test } from "bun:test";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { basename, join } from "node:path";

const ROOT = join(import.meta.dir, "..");
const manifest = JSON.parse(
  readFileSync(join(ROOT, ".aidlc-plugin", "plugin.json"), "utf8"),
);

describe("manifest", () => {
  test("name equals the plugin root directory and is not reserved", () => {
    expect(manifest.name).toBe(basename(ROOT));
    expect(manifest.name).toMatch(/^[a-z][a-z0-9-]*$/);
    expect(manifest.name.startsWith("aidlc-")).toBe(false);
    expect(["core", "aidlc"]).not.toContain(manifest.name);
  });

  test("every contributed path exists", () => {
    for (const p of Object.values(manifest.aidlc.contributes)) {
      expect(existsSync(join(ROOT, p as string))).toBe(true);
    }
  });

  test("every command script exists directly in tools/", () => {
    for (const cmd of Object.values<any>(manifest.aidlc.commands)) {
      expect(existsSync(join(ROOT, cmd.script))).toBe(true);
    }
  });
});

describe("stages, sensors, agent, scope", () => {
  const stageFiles = readdirSync(join(ROOT, "stages", "inception"));
  const stageText = stageFiles
    .map((f) => readFileSync(join(ROOT, "stages", "inception", f), "utf8"))
    .join("\n");

  test("both plugin stages ship and name the plugin", () => {
    expect(stageFiles.sort()).toEqual([
      "strictdoc-integration-extension-refinement.md",
      "strictdoc-integration-extension-sdoc-generation.md",
    ]);
    for (const f of stageFiles) {
      const text = readFileSync(join(ROOT, "stages", "inception", f), "utf8");
      expect(text).toContain("plugin: strictdoc-integration-extension");
      expect(text).toContain("- strictdoc-integration-extension-traceability");
    }
  });

  test("produced artifacts carry the plugin prefix", () => {
    expect(stageText).toContain("- strictdoc-integration-extension-refinement-report");
    expect(stageText).toContain("- strictdoc-integration-extension-traceability-report");
  });

  test("every sensor id referenced by a stage has manifest + script", () => {
    // Extract ids from the frontmatter `sensors:` blocks only. (The
    // previous version scanned every list line and passed only
    // because the pre-rename stage slug in `requires_stage:`
    // happened to spell a sensor id; after the F-S1 slug rename it
    // misread stage slugs as sensor ids.)
    const ids = new Set<string>();
    for (const f of stageFiles) {
      const text = readFileSync(join(ROOT, "stages", "inception", f), "utf8");
      const block = text.match(/^sensors:\n((?:\s+- .*\n?)+)/m)?.[1] ?? "";
      for (const entry of block.matchAll(/^\s+- (\S+)$/gm)) ids.add(entry[1]);
    }
    expect(ids.size).toBeGreaterThan(0);
    for (const id of ids) {
      expect(existsSync(join(ROOT, "sensors", `aidlc-${id}.md`))).toBe(true);
      expect(existsSync(join(ROOT, "tools", `aidlc-sensor-${id}.ts`))).toBe(true);
    }
  });

  test("agent and scope files follow the naming conventions", () => {
    expect(
      existsSync(join(ROOT, "agents", "strictdoc-integration-extension-refinement-agent.md")),
    ).toBe(true);
    expect(
      existsSync(join(ROOT, "scopes", "strictdoc-integration-extension-traceability.md")),
    ).toBe(true);
  });
});

describe("compose naming rules (F-S1)", () => {
  // The v2.11.4 compose hook and graph compiler enforce identity
  // rules the plugin validator does NOT: a plugin-owned stage slug
  // must start with "<plugin name>-" (compose drops the stage
  // otherwise), the filename stem must equal the slug, and a doctor
  // script must be named "<plugin name>-doctor.ts" (compose drops
  // a foreign-named one). v0.1.0 shipped pre-rename slugs and a
  // "strictdoc-doctor.ts", validated VALID, and composed nothing —
  // dogfooding finding F-S1. These tests pin the rules in-package.
  const pluginName: string = manifest.name;
  const stagePaths: string[] = [];
  for (const phase of readdirSync(join(ROOT, "stages"))) {
    for (const f of readdirSync(join(ROOT, "stages", phase))) {
      if (f.endsWith(".md")) stagePaths.push(join(ROOT, "stages", phase, f));
    }
  }
  const scalar = (text: string, key: string) =>
    text.match(new RegExp(`^${key}:\\s*(\\S+)\\s*$`, "m"))?.[1];

  test("every plugin stage slug carries the plugin-name prefix and equals its filename stem", () => {
    expect(stagePaths.length).toBe(3);
    for (const path of stagePaths) {
      const text = readFileSync(path, "utf8");
      const slug = scalar(text, "slug");
      expect(slug).toBeDefined();
      expect(slug!.startsWith(`${pluginName}-`)).toBe(true);
      expect(basename(path, ".md")).toBe(slug);
      expect(scalar(text, "plugin")).toBe(pluginName);
    }
  });

  test("no stage references a plugin-owned stage by a pre-rename short slug", () => {
    const shortSlugs = [
      "strictdoc-refinement",
      "strictdoc-sdoc-generation",
      "strictdoc-construction-generation",
    ].filter((s) => s !== pluginName && !s.startsWith(`${pluginName}-`));
    for (const path of stagePaths) {
      const text = readFileSync(path, "utf8");
      const requiresBlock =
        text.match(/^requires_stage:\n((?:\s+- .*\n?)+)/m)?.[1] ?? "";
      for (const entry of requiresBlock.matchAll(/^\s+- (\S+)$/gm)) {
        expect(shortSlugs).not.toContain(entry[1]);
      }
      expect(text).not.toMatch(/^slug: strictdoc-(?!integration-extension-)/m);
    }
  });

  test("the doctor script is named for this plugin, and no foreign doctor script ships", () => {
    const doctors = readdirSync(join(ROOT, "tools")).filter((f) =>
      f.endsWith("-doctor.ts"),
    );
    expect(doctors).toEqual([`${pluginName}-doctor.ts`]);
  });

  test("scope and agent filenames carry the plugin prefix", () => {
    for (const f of readdirSync(join(ROOT, "scopes"))) {
      expect(f.startsWith(`${pluginName}-`)).toBe(true);
    }
    for (const f of readdirSync(join(ROOT, "agents"))) {
      expect(f).toMatch(
        new RegExp(`^${pluginName}-[a-z][a-z0-9-]*-agent\\.md$`),
      );
    }
  });

  test("every stage sensors: entry resolves to a sensor id registered by the package", () => {
    // The graph compiler resolves a stage's `sensors:` entries
    // against the registered sensor ids and drops the stage at
    // compose on an unknown id; the plugin validator does not
    // check this at all — the same validator-blind class as F-S1
    // (fix-19 confirmation review, fix package 20). Pin it
    // in-package, across ALL phases (the older sensor test in the
    // "stages, sensors, agent, scope" block scans inception only
    // and infers registration from filenames): the registered set
    // is read from the sensor manifests' own `id:` fields, each of
    // which must also have its dispatcher script.
    const registered = new Set<string>();
    for (const f of readdirSync(join(ROOT, "sensors"))) {
      if (!f.endsWith(".md")) continue;
      const text = readFileSync(join(ROOT, "sensors", f), "utf8");
      const id = scalar(text, "id");
      expect(id).toBeDefined();
      expect(f).toBe(`aidlc-${id}.md`);
      expect(existsSync(join(ROOT, "tools", `aidlc-sensor-${id}.ts`))).toBe(
        true,
      );
      registered.add(id!);
    }
    expect(registered.size).toBeGreaterThan(0);
    for (const path of stagePaths) {
      const text = readFileSync(path, "utf8");
      const block = text.match(/^sensors:\n((?:\s+- .*\n?)+)/m)?.[1] ?? "";
      const entries = [...block.matchAll(/^\s+- (\S+)$/gm)].map((m) => m[1]);
      expect(entries.length).toBeGreaterThan(0);
      for (const entry of entries) expect(registered).toContain(entry);
    }
  });
});

describe("shipped knowledge", () => {
  const criteria = readFileSync(
    join(ROOT, "knowledge", "strictdoc-integration-extension-refinement-agent", "granularity-criteria.md"),
    "utf8",
  );

  test("criteria carry rules only — no WP1 worked answers", () => {
    for (const id of ["FR-003", "FR-005", "FR-006", "FR-007", "DE-007", "US-001", "DE-002"]) {
      expect(criteria).not.toContain(id);
    }
    // §8 is a pointer to the non-shipped examples doc, not the examples.
    expect(criteria).toContain("Kept separately");
    expect(criteria).not.toContain("Decided (criteria");
    expect(criteria).not.toContain("Expected proposals");
  });

  test("criteria carry the GC-N0 and GC-N7 rules", () => {
    expect(criteria).toContain("GC-N0");
    expect(criteria).toContain("GC-N7");
  });
});

describe("fixtures", () => {
  test("blind fixture has no outcome labels and no applied WP1 splits", () => {
    const raw = readFileSync(
      join(ROOT, "tests", "fixtures", "blind", "elements.json"),
      "utf8",
    );
    for (const label of ["(compound", "(atomic", "no-split control"]) {
      expect(raw).not.toContain(label);
    }
    const data = JSON.parse(raw);
    for (const uid of ["FR-005", "FR-006", "DE-007"]) {
      const el = data.elements.find((e: any) => e.uid === uid);
      expect(el.parts).toBeUndefined();
    }
  });

  test("wp1 fixture keeps the run-1 proposals and expectation", () => {
    expect(
      existsSync(join(ROOT, "tests", "fixtures", "wp1", "proposals-run1.json")),
    ).toBe(true);
    const exp = JSON.parse(
      readFileSync(join(ROOT, "tests", "fixtures", "wp1", "expectation.json"), "utf8"),
    );
    expect(exp.relations_total).toBe(46);
  });
});

describe("construction extension (WP5)", () => {
  const perUnitStages = [
    "functional-design",
    "nfr-requirements",
    "nfr-design",
    "infrastructure-design",
    "code-generation",
  ];

  test("every per-unit construction stage has a contribution", () => {
    for (const stage of perUnitStages) {
      const path = join(ROOT, "contributions", "construction", `${stage}.md`);
      expect(existsSync(path)).toBe(true);
      const text = readFileSync(path, "utf8");
      expect(text).toContain(`target: ${stage}`);
      expect(text).toContain("plugin: strictdoc-integration-extension");
      expect(text).toContain("- strictdoc-integration-extension-traceability");
      expect(text).toContain(`strictdoc-elements-${stage}.json`);
    }
  });

  test("the construction generation stage ships and is scoped", () => {
    const dir = join(ROOT, "stages", "construction");
    expect(readdirSync(dir)).toEqual([
      "strictdoc-integration-extension-construction-generation.md",
    ]);
    const text = readFileSync(
      join(dir, "strictdoc-integration-extension-construction-generation.md"),
      "utf8",
    );
    expect(text).toContain("plugin: strictdoc-integration-extension");
    expect(text).toContain("- strictdoc-integration-extension-traceability");
    expect(text).toContain("- strictdoc-integration-extension-construction-report");
  });

  test("scope file covers the construction stages", () => {
    const scope = readFileSync(
      join(ROOT, "scopes", "strictdoc-integration-extension-traceability.md"),
      "utf8",
    );
    for (const stage of perUnitStages) {
      expect(scope.toLowerCase()).toContain(stage.replace(/-/g, " "));
    }
  });
});

const toolsDir = process.env.AIDLC_TOOLS_DIR;
describe.skipIf(!toolsDir)("official validator", () => {
  test("aidlc-plugin-validate passes on this package", () => {
    const proc = Bun.spawnSync([
      "bun",
      join(toolsDir!, "aidlc-plugin-validate.ts"),
      ROOT,
      "--json",
    ]);
    const out = JSON.parse(proc.stdout.toString());
    expect(out.valid).toBe(true);
  });
});
