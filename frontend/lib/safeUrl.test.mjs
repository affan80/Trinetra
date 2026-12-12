// Tests for issue #77 (R-29): untrusted source URLs may only become links when they are http(s).
// Run with `npm test` (Node's built-in test runner; no extra dependencies).
import assert from "node:assert/strict";
import test from "node:test";
import { appendSourceLine, safeExternalUrl } from "./safeUrl.ts";

const UNSAFE = [
  "javascript:alert(1)",
  "JAVASCRIPT:alert(1)",
  " javascript:alert(1)",
  "java\tscript:alert(1)",
  "data:text/html,<script>alert(1)</script>",
  "vbscript:msgbox(1)",
  "file:///etc/passwd",
  "//evil.example/path",
  "/relative/path",
  "not a url",
  "https://",
  "",
  null,
  undefined,
];

test("safeExternalUrl rejects every non-http(s) or malformed URL", () => {
  for (const value of UNSAFE) assert.equal(safeExternalUrl(value), null, String(value));
});

test("safeExternalUrl keeps http and https URLs", () => {
  assert.equal(safeExternalUrl("https://example.org/a?b=1#c"), "https://example.org/a?b=1#c");
  assert.equal(safeExternalUrl("http://example.org"), "http://example.org/");
  assert.equal(safeExternalUrl("HTTPS://Example.org/x"), "https://example.org/x");
});

// Minimal stand-in for the DOM API that LeafletMap uses, so the helper is tested without a browser.
function fakeDocument() {
  return {
    createElement(tag) {
      return { tagName: tag.toUpperCase(), textContent: "", attributes: {}, setAttribute(name, value) { this.attributes[name] = value; } };
    },
  };
}

function fakeParent() {
  return { children: [], append(child) { this.children.push(child); } };
}

test("appendSourceLine renders unsafe URLs as plain text, never as a link", () => {
  for (const url of ["javascript:alert(1)", "data:text/html,x"]) {
    const parent = fakeParent();
    appendSourceLine(fakeDocument(), parent, "Source: headline", url);
    const [line] = parent.children;
    assert.equal(line.tagName, "SPAN");
    assert.equal(line.textContent, "Source: headline");
    assert.deepEqual(line.attributes, {});
  }
});

test("appendSourceLine renders http(s) URLs as safe external links", () => {
  const parent = fakeParent();
  appendSourceLine(fakeDocument(), parent, "Source: headline", "https://example.org/story");
  const [line] = parent.children;
  assert.equal(line.tagName, "A");
  assert.equal(line.textContent, "Source: headline");
  assert.deepEqual(line.attributes, { href: "https://example.org/story", target: "_blank", rel: "noopener noreferrer" });
});
