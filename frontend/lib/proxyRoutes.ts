// Routes the web proxy (pages/api/backend/[...path].ts) forwards to /api/v1. The spike pages' routes are forwarded
// only in a spike build (NEXT_PUBLIC_SPIKE=1), where the backend also runs with TRINETRA_SPIKE=true (#121 item 4).
const PRODUCT_ROUTES = /^(overview(?:\/lineage\/[^/]+)?|incidents\/[^/]+|source-audit(?:\/(?:outputs|map))?|auth\/(?:login|register)|watchlists|collection-jobs|alerts|hotspots)$/;
const SPIKE_ROUTES = /^spike\/(?:report|evidence-records)$/;

export function proxyAllows(route: string, spike: boolean): boolean {
  return PRODUCT_ROUTES.test(route) || (spike && SPIKE_ROUTES.test(route));
}
