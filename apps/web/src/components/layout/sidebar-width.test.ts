import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const root = join(__dirname);

describe("sidebar width source of truth", () => {
  it("defines a single CSS width token and wires shell + sidebar to it", () => {
    const globals = readFileSync(join(root, "../../app/globals.css"), "utf8");
    const sidebar = readFileSync(join(root, "app-sidebar.tsx"), "utf8");
    const shell = readFileSync(join(root, "app-shell.tsx"), "utf8");

    expect(globals).toMatch(/--app-sidebar-width:\s*18\.75rem/);
    expect(globals).toMatch(/--spacing-sidebar:\s*var\(--app-sidebar-width\)/);

    expect(sidebar).toContain("w-sidebar");
    expect(sidebar).not.toMatch(/\bw-72\b/);
    expect(sidebar).not.toMatch(/\bw-64\b/);

    expect(shell).toContain("pl-sidebar");
    expect(shell).not.toMatch(/\bpl-72\b/);
    expect(shell).not.toMatch(/\bpl-64\b/);
    expect(shell).toContain("min-w-0");
  });

  it("keeps Quality Management System as a single navigation label", () => {
    const navigation = readFileSync(join(root, "../../config/navigation.ts"), "utf8");
    expect(navigation).toContain('label: "Quality Management System"');
  });
});
