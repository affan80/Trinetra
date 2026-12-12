import { apiUrl } from "@/lib/desktop";
import type { IncidentContext, Lineage, Overview, RawCollectionPage, SourceAudit, SourceMap } from "@/types/overview";

export const tokenKey = "trinetra_token";

export async function request<T>(path: string, token?: string, body?: object): Promise<T> {
  const response = await fetch(apiUrl(path), {
    method: body ? "POST" : "GET",
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  const payload = await response.json();
  if (!response.ok) {
    const detail = payload.detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status})`);
  }
  return payload as T;
}

export const getOverview = (token: string) => request<Overview>("overview", token);
export const getLineage = (recordId: string, token: string) => request<Lineage>(`overview/lineage/${encodeURIComponent(recordId)}`, token);
export const getSourceAudit = (token: string) => request<SourceAudit>("source-audit", token);
export const getSourceMap = (token: string) => request<SourceMap>("source-audit/map", token);
export const getIncident = (id: string, token: string, locationId?: string | null) => request<IncidentContext>(`incidents/${encodeURIComponent(id)}${locationId ? `?location=${encodeURIComponent(locationId)}` : ""}`, token);
export const getSourceOutputs = (token: string, query = "") => request<RawCollectionPage>(`source-audit/outputs${query ? `?${query}` : ""}`, token);
