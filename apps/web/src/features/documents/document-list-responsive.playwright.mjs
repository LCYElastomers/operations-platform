/**
 * Browser viewport checks for Document Control list layout.
 * Run: node src/features/documents/document-list-responsive.playwright.mjs
 */
import { chromium } from "playwright";

const VIEWPORTS = [
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1600x900", width: 1600, height: 900 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "1100x700", width: 1100, height: 700 },
];

const HTML = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <style>
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: system-ui, sans-serif; background: #f8fafc; color: #0f172a; }
    .page { min-width: 0; max-width: 100%; padding: 1.5rem; }
    .panel { min-width: 0; overflow: hidden; border: 1px solid #e2e8f0; background: #fff; border-radius: 0.5rem; }
    .row { border-bottom: 1px solid #e2e8f0; }
    .row:last-child { border-bottom: 0; }
    .min-w-0 { min-width: 0; }
    .truncate { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .wrap { overflow-wrap: anywhere; word-break: break-word; }
    .actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 0.25rem; min-width: 0; }
    .btn { border: 1px solid #cbd5e1; background: #fff; border-radius: 0.375rem; padding: 0.35rem 0.65rem; font-size: 0.875rem; white-space: nowrap; }
    .meta { display: flex; flex-wrap: wrap; gap: 0.5rem 0.75rem; font-size: 0.75rem; color: #64748b; }
    .badge { display: inline-flex; border-radius: 999px; padding: 0.125rem 0.5rem; font-size: 0.75rem; background: #fee2e2; color: #991b1b; }
    .mobile { display: block; padding: 1rem; }
    .tablet, .desktop { display: none; padding: 1rem; }
    @media (min-width: 768px) {
      .mobile { display: none; }
      .tablet { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0.75rem; }
    }
    @media (min-width: 1280px) {
      .tablet { display: none; }
      .desktop {
        display: grid;
        grid-template-columns: 9.5rem minmax(0, 1.6fr) 7.5rem 7rem minmax(12rem, auto);
        gap: 1rem;
        align-items: center;
      }
    }
  </style>
</head>
<body>
  <main class="page" id="page">
    <div class="panel" id="list">
      <div class="row">
        <div class="mobile">
          <p class="truncate" style="font-family: ui-monospace, monospace; font-size: 0.75rem; font-weight: 600;" title="QMS-QUALITY-CONTROL-PROCEDURE-00042-REV-LONG">QMS-QUALITY-CONTROL-PROCEDURE-00042-REV-LONG</p>
          <p class="wrap" style="font-size: 0.875rem; font-weight: 500;">Calibration and verification procedure for laboratory analytical balances including quarterly cross-checks and extended plant-area instructions that must not expand the layout indefinitely</p>
          <p style="font-size: 0.75rem; color: #64748b;">Quality</p>
          <div class="meta" style="margin-top: 0.5rem;">
            <span class="badge">Overdue</span>
            <span>Review due 2026-01-15</span>
            <span class="badge" style="background:#dbeafe;color:#1e40af;">In Progress</span>
          </div>
          <div class="meta" style="margin-top: 0.5rem;">
            <span>SOP</span><span>Annual</span><span>Reviewer Pat</span><span>Assignment due 2026-03-20</span>
          </div>
          <div class="actions" style="margin-top: 0.75rem;">
            <button class="btn" type="button">Manage Review</button>
            <button class="btn" type="button">Open Document</button>
            <button class="btn" type="button">More</button>
          </div>
        </div>
        <div class="tablet">
          <div class="min-w-0">
            <p class="truncate" style="font-family: ui-monospace, monospace; font-size: 0.75rem; font-weight: 600;">QMS-QUALITY-CONTROL-PROCEDURE-00042-REV-LONG</p>
            <p class="wrap" style="font-size: 0.875rem; font-weight: 500;">Calibration and verification procedure for laboratory analytical balances including quarterly cross-checks and extended plant-area instructions that must not expand the layout indefinitely</p>
            <div class="meta"><span>Quality</span><span>SOP</span><span>Annual</span><span>Reviewer Pat</span></div>
          </div>
          <div class="actions">
            <button class="btn" type="button">Manage Review</button>
            <button class="btn" type="button">Open</button>
            <button class="btn" type="button">More</button>
          </div>
        </div>
        <div class="desktop">
          <p class="min-w-0 truncate" style="font-family: ui-monospace, monospace; font-size: 0.75rem; font-weight: 600;">QMS-QUALITY-CONTROL-PROCEDURE-00042-REV-LONG</p>
          <div class="min-w-0">
            <p class="truncate" style="font-size: 0.875rem; font-weight: 500;" title="long">Calibration and verification procedure for laboratory analytical balances including quarterly cross-checks and extended plant-area instructions that must not expand the layout indefinitely</p>
            <div class="meta"><span>Quality</span><span>SOP</span><span>Annual</span><span>Reviewer Pat</span></div>
          </div>
          <div><span class="badge">Overdue</span></div>
          <p>2026-01-15</p>
          <div class="actions">
            <button class="btn" type="button">Manage Review</button>
            <button class="btn" type="button">Open Document</button>
            <button class="btn" type="button">More</button>
          </div>
        </div>
      </div>
    </div>
  </main>
</body>
</html>`;

async function main() {
  const browser = await chromium.launch({ headless: true });
  const results = [];
  try {
    for (const viewport of VIEWPORTS) {
      const page = await browser.newPage({ viewport });
      await page.setContent(HTML, { waitUntil: "load" });
      const metrics = await page.evaluate(() => {
        const doc = document.documentElement;
        const pageEl = document.getElementById("page");
        const manageVisible = [...document.querySelectorAll("button")].some((button) => {
          if (!button.textContent?.includes("Manage Review")) return false;
          const rect = button.getBoundingClientRect();
          if (rect.width <= 0 || rect.height <= 0) return false;
          let node = button;
          while (node) {
            const style = window.getComputedStyle(node);
            if (style.display === "none" || style.visibility === "hidden") return false;
            node = node.parentElement;
          }
          return true;
        });
        return {
          scrollWidth: doc.scrollWidth,
          clientWidth: doc.clientWidth,
          pageScrollWidth: pageEl?.scrollWidth ?? 0,
          pageClientWidth: pageEl?.clientWidth ?? 0,
          manageVisible,
        };
      });
      const overflow = metrics.scrollWidth > metrics.clientWidth + 1;
      const pageOverflow = metrics.pageScrollWidth > metrics.pageClientWidth + 1;
      results.push({
        viewport: viewport.name,
        overflow,
        pageOverflow,
        manageVisible: metrics.manageVisible,
        scrollWidth: metrics.scrollWidth,
        clientWidth: metrics.clientWidth,
      });
      await page.close();
    }
  } finally {
    await browser.close();
  }

  const failed = results.filter((row) => row.overflow || row.pageOverflow || !row.manageVisible);
  console.log(JSON.stringify({ ok: failed.length === 0, results }, null, 2));
  if (failed.length > 0) process.exit(1);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
