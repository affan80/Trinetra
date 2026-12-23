// Which /api/backend routes the web proxy forwards (#121 item 4: spike pages behind NEXT_PUBLIC_SPIKE=1 on the web).
import assert from "node:assert/strict";
import test from "node:test";
import { proxyAllows } from "./proxyRoutes.ts";

const PRODUCT = ["overview", "overview/lineage/rec-1", "incidents/abc", "source-audit", "source-audit/outputs",
  "source-audit/map", "auth/login", "auth/register", "watchlists", "collection-jobs", "alerts", "hotspots"];

test("product routes are forwarded with or without the spike flag", () => {
  for (const route of PRODUCT) {
    assert.equal(proxyAllows(route, false), true, route);
    assert.equal(proxyAllows(route, true), true, route);
  }
});

test("spike routes are forwarded only with the spike flag", () => {
  for (const route of ["spike/report", "spike/evidence-records"]) {
    assert.equal(proxyAllows(route, true), true, route);
    assert.equal(proxyAllows(route, false), false, route);
  }
});

test("other routes are refused", () => {
  for (const route of ["sources", "spike/other", "spike", "overview/lineage/a/b", "auth/admin", "../etc", "alerts/x", "hotspotsx"]) {
    assert.equal(proxyAllows(route, true), false, route);
  }
});
