// Untrusted source URLs (collected from third-party feeds) may only become clickable links when they are
// absolute http(s) URLs. Anything else, such as javascript:, data:, vbscript:, file: or relative URLs, is shown
// as plain text. Issue #77 (risk R-29).

const ALLOWED_PROTOCOLS = new Set(["http:", "https:"]);

export function safeExternalUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return ALLOWED_PROTOCOLS.has(url.protocol) && url.hostname ? url.href : null;
  } catch {
    return null;
  }
}

export const EXTERNAL_LINK_REL = "noopener noreferrer";

type MinimalElement = { textContent: string | null; setAttribute(name: string, value: string): void };
type MinimalDocument = { createElement(tag: "a" | "span"): MinimalElement };
type MinimalParent = { append(child: never): void };

// DOM-built links (for example in Leaflet popups) bypass React's own URL handling, so they go through this.
export function appendSourceLine(doc: MinimalDocument, parent: MinimalParent, text: string, url: string | null | undefined) {
  const href = safeExternalUrl(url);
  const line = doc.createElement(href ? "a" : "span");
  line.textContent = text;
  if (href) {
    line.setAttribute("href", href);
    line.setAttribute("target", "_blank");
    line.setAttribute("rel", EXTERNAL_LINK_REL);
  }
  parent.append(line as never);
  return line;
}
