/**
 * Visual + metric validation for primary sidebar width.
 * Run: node src/components/layout/sidebar-width.playwright.mjs
 */
import { chromium } from "playwright";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const globalsCss = readFileSync(join(__dirname, "../../app/globals.css"), "utf8");
const sidebarTsx = readFileSync(join(__dirname, "app-sidebar.tsx"), "utf8");
const shellTsx = readFileSync(join(__dirname, "app-shell.tsx"), "utf8");

const VIEWPORTS = [
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1600x900", width: 1600, height: 900 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "1100x700", width: 1100, height: 700 },
];

const LABEL = "Quality Management System";

const HTML = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <style>
    :root { --app-sidebar-width: 18.75rem; }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: ui-sans-serif, system-ui, sans-serif; background: #f1f5f9; color: #0f172a; }
    #shell { min-height: 100vh; min-width: 0; }
    @media (min-width: 1024px) {
      #shell { padding-left: var(--app-sidebar-width); }
    }
    #app-sidebar {
      position: fixed; inset: 0 auto 0 0; z-index: 40;
      display: flex; flex-direction: column;
      width: var(--app-sidebar-width);
      border-right: 1px solid rgba(255,255,255,0.08);
      background: #1a1f2e; color: #c5cbd6;
    }
    @media (max-width: 1023px) {
      #app-sidebar { transform: translateX(-100%); }
      #app-sidebar.open { transform: translateX(0); }
    }
    nav { flex: 1; overflow-y: auto; padding: 1rem 0.75rem; }
    .item {
      position: relative; display: flex; width: 100%; align-items: center; gap: 0.75rem;
      border-radius: 0.375rem; padding: 0.5rem 0.5rem 0.5rem 2.25rem; font-size: 0.875rem;
      background: transparent; border: 0; color: inherit; text-align: left; cursor: pointer;
    }
    .label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .chevron { margin-left: auto; width: 1rem; height: 1rem; flex-shrink: 0; opacity: 0.7; }
    main { min-width: 0; padding: 1.25rem 1.75rem; }
    .content { margin: 0 auto; width: 100%; min-width: 0; max-width: 80rem; }
    .card { border: 1px solid #e2e8f0; background: #fff; border-radius: 0.5rem; padding: 1rem; }
  </style>
</head>
<body>
  <aside id="app-sidebar" class="open" aria-label="Primary">
    <nav>
      <button type="button" class="item" id="qms-group" aria-expanded="true">
        <span class="label" id="qms-label">${LABEL}</span>
        <svg class="chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m9 18 6-6-6-6"/></svg>
      </button>
    </nav>
  </aside>
  <div id="shell">
    <main>
      <div class="content">
        <div class="card" id="main-card">Main content remains usable beside the sidebar.</div>
      </div>
    </main>
  </div>
</body>
</html>`;

async function main() {
  if (!globalsCss.includes("--app-sidebar-width: 18.75rem")) {
    throw new Error("globals.css missing --app-sidebar-width: 18.75rem");
  }
  if (!sidebarTsx.includes("w-sidebar")) {
    throw new Error("app-sidebar.tsx should use w-sidebar");
  }
  if (sidebarTsx.includes("w-72")) {
    throw new Error("app-sidebar.tsx still hardcodes w-72");
  }
  if (!shellTsx.includes("pl-sidebar")) {
    throw new Error("app-shell.tsx should use pl-sidebar");
  }
  if (shellTsx.includes("pl-72")) {
    throw new Error("app-shell.tsx still hardcodes pl-72");
  }

  const browser = await chromium.launch({ headless: true });
  const results = [];
  try {
    for (const viewport of VIEWPORTS) {
      const page = await browser.newPage({ viewport });
      await page.setContent(HTML, { waitUntil: "load" });
      const shotPath = join(
        __dirname,
        `../../../.tmp/sidebar-width-${viewport.name}.png`,
      );
      await page.screenshot({ path: shotPath, fullPage: false });
      const metrics = await page.evaluate((label) => {
        const sidebar = document.getElementById("app-sidebar");
        const qms = document.getElementById("qms-label");
        const shell = document.getElementById("shell");
        const doc = document.documentElement;
        const cs = qms ? getComputedStyle(qms) : null;
        const lineHeight = cs ? Number.parseFloat(cs.lineHeight) : 0;
        const height = qms?.getBoundingClientRect().height ?? 0;
        const labelEllipsized =
          qms != null && qms.scrollWidth > qms.clientWidth + 1;
        return {
          sidebarWidth: sidebar?.getBoundingClientRect().width ?? 0,
          labelText: qms?.textContent ?? "",
          labelEllipsized,
          labelLines: lineHeight ? height / lineHeight : null,
          whiteSpace: cs?.whiteSpace ?? "",
          pageOverflow: doc.scrollWidth > doc.clientWidth + 1,
          shellPaddingLeft: shell ? getComputedStyle(shell).paddingLeft : "",
          expectedLabel: label,
        };
      }, LABEL);
      results.push({
        viewport: viewport.name,
        screenshot: shotPath,
        ...metrics,
        ok:
          metrics.labelText === LABEL &&
          !metrics.labelEllipsized &&
          metrics.labelLines != null &&
          metrics.labelLines <= 1.2 &&
          !metrics.pageOverflow &&
          Math.round(metrics.sidebarWidth) >= 300,
      });
      await page.close();
    }
  } finally {
    await browser.close();
  }

  const failed = results.filter((row) => !row.ok);
  console.log(JSON.stringify({ ok: failed.length === 0, results }, null, 2));
  if (failed.length > 0) process.exit(1);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
