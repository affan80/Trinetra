//! The `trinetra-app` URI scheme: path rewrite onto the static export, start path, CSP and origin checks.

use url::Url;

pub const SCHEME: &str = "trinetra-app";
pub const ORIGIN: &str = "trinetra-app://localhost";
pub const DEFAULT_SERVER_ORIGIN: &str = "http://127.0.0.1:8000";

/// Maps a request pathname onto a file in the static export. Same mapping as `rewriteAppPath`
/// (`frontend/lib/desktop.ts`).
pub fn resolve(path: &str) -> String {
    if !is_safe_path(path) {
        return "/404.html".to_owned();
    }
    if path.starts_with("/incidents/") && path != "/incidents/" {
        return "/incidents/_/index.html".to_owned();
    }
    if path == "/" {
        return "/index.html".to_owned();
    }
    let last = &path[path.rfind('/').map_or(0, |i| i + 1)..];
    if last.contains('.') {
        return path.to_owned();
    }
    format!("{}/index.html", path.trim_end_matches('/'))
}

/// Percent-decodes once, strictly like JavaScript's `decodeURIComponent`: a `%` not followed by two hex digits,
/// or bytes that are not UTF-8, are errors.
pub fn decode_once(text: &str) -> Option<String> {
    let bytes = text.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' {
            let hex = bytes.get(i + 1..i + 3)?;
            let value = std::str::from_utf8(hex).ok().and_then(|h| u8::from_str_radix(h, 16).ok())?;
            if !hex.iter().all(u8::is_ascii_hexdigit) {
                return None;
            }
            out.push(value);
            i += 3;
        } else {
            out.push(bytes[i]);
            i += 1;
        }
    }
    String::from_utf8(out).ok()
}

/// Same rule as `isSafePath` in `frontend/lib/desktop.ts`: no `..` segment, backslash or NUL, raw or decoded,
/// and the path must decode.
fn is_safe_path(path: &str) -> bool {
    let Some(decoded) = decode_once(path) else { return false };
    let bad_char = |s: &str| s.contains('\\') || s.contains('\0');
    let dot_dot = |s: &str| s.split('/').any(|segment| segment == "..");
    !(bad_char(path) || bad_char(&decoded) || dot_dot(path) || dot_dot(&decoded))
}

const MAX_START_PATH: usize = 2048;

/// `TRINETRA_START_PATH` validation: an absolute app path (optionally with a query), else `/`.
pub fn start_path(raw: Option<&str>) -> String {
    let Some(raw) = raw else { return "/".to_owned() };
    let path = raw.split_once('?').map_or(raw, |(path, _)| path);
    let acceptable = raw.starts_with('/')
        && !raw.starts_with("//")
        && raw.len() <= MAX_START_PATH
        && !raw.contains("://")
        && !raw.chars().any(|c| c.is_whitespace() || c.is_control() || c == '\\')
        && is_safe_path(path);
    if acceptable { raw.to_owned() } else { "/".to_owned() }
}

/// True only for URLs on the app origin.
pub fn is_app_url(url: &Url) -> bool {
    url.scheme() == SCHEME && url.host_str() == Some("localhost") && url.port().is_none()
}

/// The server origin must be `https://host[:port]`, or plain `http` on loopback only, with no path.
pub fn validate_server_origin(origin: &str) -> Result<(), String> {
    let allowed = |c: char| c.is_ascii_alphanumeric() || matches!(c, '.' | ':' | '/' | '-' | '[' | ']');
    if origin.is_empty() || !origin.chars().all(allowed) {
        return Err(format!("invalid server origin {origin:?}"));
    }
    let url = Url::parse(origin).map_err(|e| format!("invalid server origin {origin:?}: {e}"))?;
    let host = url.host_str().ok_or_else(|| format!("server origin {origin:?} has no host"))?;
    let loopback = matches!(host, "127.0.0.1" | "localhost" | "[::1]");
    let scheme_ok = url.scheme() == "https" || (url.scheme() == "http" && loopback);
    let bare = url.path() == "/" && !origin.ends_with('/') && url.username().is_empty() && url.query().is_none();
    if scheme_ok && bare {
        Ok(())
    } else {
        Err(format!("server origin {origin:?} must be https://host[:port] (plain http only on loopback), no path"))
    }
}

/// The CSP sent with every page of the app protocol. `frame_src` is the isolation frame origin.
pub fn csp(server_origin: &str, frame_src: &str) -> String {
    format!(
        "default-src 'self'; connect-src 'self' ipc: http://ipc.localhost {server_origin}; \
         img-src 'self' data: https://a.tile.openstreetmap.fr https://server.arcgisonline.com; \
         style-src 'self' 'unsafe-inline'; frame-src {frame_src}; object-src 'none'"
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    // SHARED CASE TABLE: copied verbatim from frontend/lib/desktop.test.mjs (REWRITE_CASES).
    const REWRITE_CASES: &[(&str, &str)] = &[
        ("/incidents/3f1c9a52-7b1e-4c0d-9a55-0e1f2a3b4c5d", "/incidents/_/index.html"),
        ("/incidents/abc/", "/incidents/_/index.html"),
        ("/", "/index.html"),
        ("/collection", "/collection/index.html"),
        ("/_next/static/x.js", "/_next/static/x.js"),
        ("/incidents/../etc", "/404.html"),
        ("/a/../../etc", "/404.html"),
        ("/../x", "/404.html"),
        ("/_next/../../x.js", "/404.html"),
        ("/../../etc/passwd.txt", "/404.html"),
        ("/%2e%2e/x", "/404.html"),
        ("/%2E%2E/x", "/404.html"),
        ("/.%2e/x", "/404.html"),
        ("/incidents/%2e%2e/etc", "/404.html"),
        ("/a\\b", "/404.html"),
        ("/a%5Cb", "/404.html"),
        ("/a%00b", "/404.html"),
        ("/a\u{0000}b", "/404.html"),
        ("/%zz", "/404.html"),
        ("/a..b", "/a..b"),
    ];

    #[test]
    fn resolve_matches_the_shared_rewrite_cases() {
        for (input, expected) in REWRITE_CASES {
            assert_eq!(resolve(input), *expected, "resolve({input:?})");
        }
    }

    #[test]
    fn resolve_decodes_exactly_once() {
        // %252e decodes once to the literal "%2e", which is not a dot segment.
        assert_eq!(resolve("/%252e%252e/x.js"), "/%252e%252e/x.js");
        assert_eq!(resolve("/a%2F..%2Fb"), "/404.html");
        assert_eq!(resolve("/%"), "/404.html");
        assert_eq!(resolve("/%C3"), "/404.html");
    }

    #[test]
    fn start_path_accepts_app_paths() {
        assert_eq!(start_path(None), "/");
        assert_eq!(start_path(Some("/")), "/");
        assert_eq!(start_path(Some("/collection")), "/collection");
        let incident = "/incidents/3f1c9a52-7b1e-4c0d-9a55-0e1f2a3b4c5d/?location=x&run=2026-12-12T10:00:00Z";
        assert_eq!(start_path(Some(incident)), incident);
    }

    #[test]
    fn start_path_rejects_everything_else() {
        for bad in [
            "",
            "collection",
            "//evil.example/x",
            "https://evil.example/",
            "javascript:alert(1)",
            "/redirect?to=https://evil.example",
            "/\\evil.example",
            "/../etc/passwd",
            "/%2e%2e/x",
            "/a\nb",
            "/a b",
        ] {
            assert_eq!(start_path(Some(bad)), "/", "accepted {bad:?}");
        }
        assert_eq!(start_path(Some(&format!("/{}", "a".repeat(4096)))), "/");
    }

    #[test]
    fn only_the_app_origin_is_an_app_url() {
        let ok = |s: &str| is_app_url(&Url::parse(s).unwrap());
        assert!(ok("trinetra-app://localhost/"));
        assert!(ok("trinetra-app://localhost/incidents/abc/?location=x"));
        assert!(!ok("trinetra-app://evil/"));
        assert!(!ok("trinetra-app://localhost:8080/"));
        assert!(!ok("tauri://localhost/"));
        assert!(!ok("https://example.org/"));
        assert!(!ok("http://127.0.0.1:8000/"));
        assert!(!ok("about:blank"));
    }

    #[test]
    fn server_origin_rules() {
        assert!(validate_server_origin("http://127.0.0.1:8000").is_ok());
        assert!(validate_server_origin("http://localhost:8000").is_ok());
        assert!(validate_server_origin("https://trinetra.example.org").is_ok());
        assert!(validate_server_origin("http://trinetra.example.org").is_err());
        assert!(validate_server_origin("https://trinetra.example.org/api").is_err());
        assert!(validate_server_origin("https://trinetra.example.org/").is_err());
        assert!(validate_server_origin("ftp://127.0.0.1").is_err());
        assert!(validate_server_origin("http://127.0.0.1:8000 'unsafe-inline'").is_err());
        assert!(validate_server_origin("").is_err());
    }

    #[test]
    fn csp_is_the_configured_policy_with_the_isolation_frame() {
        let conf: serde_json::Value =
            serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        let configured = conf["app"]["security"]["csp"].as_str().unwrap();
        // tauri.conf.json carries the declared policy with the default origin and no frames.
        assert_eq!(configured, csp(DEFAULT_SERVER_ORIGIN, "'none'"));
        assert_eq!(
            csp(DEFAULT_SERVER_ORIGIN, "isolation-x:"),
            "default-src 'self'; connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:8000; \
             img-src 'self' data: https://a.tile.openstreetmap.fr https://server.arcgisonline.com; \
             style-src 'self' 'unsafe-inline'; frame-src isolation-x:; object-src 'none'"
        );
    }
}
