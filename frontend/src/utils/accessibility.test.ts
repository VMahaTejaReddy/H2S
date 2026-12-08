import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const FRONTEND_ROOT = join(dirname(fileURLToPath(import.meta.url)), "../..");

function readSrc(relPath: string): string {
  return readFileSync(join(FRONTEND_ROOT, relPath), "utf8");
}

test("index.html defines document language and page title", () => {
  const html = readSrc("index.html");
  assert.match(html, /<html[^>]*\blang="en"/);
  assert.match(html, /<title>.+<\/title>/);
});

test("App.tsx provides semantic landmarks, skip link, live alerts, and WAI-ARIA tabs", () => {
  const app = readSrc("src/App.tsx");
  for (const marker of [
    "Skip to Command Panel",
    "<header",
    "<main",
    "<aside",
    'role="alert"',
    'aria-live="polite"',
    'role="tablist"',
    'role="tab"',
    "aria-selected=",
    "aria-controls=",
    'role="tabpanel"',
    "ArrowRight",
    "ArrowLeft",
    "Home",
    "End",
    "focus-visible:ring-2",
  ]) {
    assert.ok(app.includes(marker), `App.tsx missing accessibility marker: ${marker}`);
  }
});

test("Interactive forms, status badges, progress bars, and map overlays include ARIA semantics", () => {
  const approval = readSrc("src/features/approvals/ApprovalQueue.tsx");
  assert.ok(approval.includes('aria-live="assertive"'));
  assert.ok(approval.includes("aria-label={`Authorization note for ${item.id}`}"));

  const logistics = readSrc("src/features/logistics/DispatchInventoryPanel.tsx");
  assert.ok(logistics.includes('htmlFor="sos-textarea"'));
  assert.ok(logistics.includes('aria-label="SOS emergency message"'));
  assert.ok(logistics.includes('aria-label="Target location node"'));
  assert.ok(logistics.includes('role="progressbar"'));
  assert.ok(logistics.includes("aria-valuenow={availPct}"));
  assert.ok(logistics.includes("aria-valuemin={0}"));
  assert.ok(logistics.includes("aria-valuemax={100}"));

  const matrix = readSrc("src/features/observability/AgentMatrixView.tsx");
  assert.ok(matrix.includes('aria-label="Filter trace by agent"'));
  assert.ok(matrix.includes('aria-label="Filter trace by status"'));

  const badge = readSrc("src/components/AccessibleBadge.tsx");
  assert.ok(badge.includes('aria-hidden="true"'));
  assert.ok(badge.includes("{label}"));

  const map = readSrc("src/features/map/FloodLeafletMap.tsx");
  assert.ok(map.includes('role="group"'));
  assert.ok(map.includes('aria-label="Map base layer"'));
  assert.ok(map.includes("aria-pressed={baseLayer ==="));
  assert.ok(map.includes('el.setAttribute("tabindex", "-1")'));
  assert.ok(map.includes('el.setAttribute("aria-hidden", "true")'));
});
