pub mod bridge;
pub mod deep_link;
pub mod files;
pub mod protocol;
pub mod token;
pub mod update;

use std::borrow::Cow;

use tauri::http::{header, Response, StatusCode};
use tauri::webview::NewWindowResponse;
use tauri::{Manager, Url, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_deep_link::DeepLinkExt;

/// Frame origin of the isolation iframe, which the page CSP must allow.
fn isolation_frame_src(pattern: &tauri::Pattern) -> String {
    match pattern {
        tauri::Pattern::Isolation { schema, .. } if cfg!(any(windows, target_os = "android")) => {
            format!("http://{schema}.localhost")
        }
        tauri::Pattern::Isolation { schema, .. } => format!("{schema}:"),
        _ => "'none'".to_owned(),
    }
}

fn app_url(path: &str) -> Url {
    Url::parse(&format!("{}{}", protocol::ORIGIN, path)).expect("app paths are validated")
}

fn open_deep_link(app: &tauri::AppHandle, url: &Url) {
    match deep_link::parse(url.as_str()) {
        Ok(route) => {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.navigate(app_url(&route.path()));
                let _ = window.set_focus();
            }
        }
        Err(error) => eprintln!("trinetra: rejected deep link ({error:?})"),
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    // reqwest (updater, update reports) is built with rustls and no default crypto provider; pick ring once.
    // ring is what the dependency tree already compiles; its provider is deprecated only for lacking post-quantum
    // key exchange, which the loopback-only spike traffic does not need. Product builds pick the provider in #33.
    #[allow(deprecated)]
    let _ = rustls::crypto::ring::default_provider().install_default();
    let server_origin = bridge::server_origin();
    if let Err(error) = protocol::validate_server_origin(server_origin) {
        panic!("{error}");
    }
    let context = tauri::generate_context!();
    let csp = protocol::csp(server_origin, &isolation_frame_src(context.pattern()));

    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_deep_link::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .register_uri_scheme_protocol(protocol::SCHEME, move |ctx, request| {
            let resolved = protocol::resolve(request.uri().path());
            let lookup = protocol::decode_once(&resolved).unwrap_or_else(|| "/404.html".to_owned());
            let resolver = ctx.app_handle().asset_resolver();
            let (status, asset) = match resolver.get(lookup) {
                Some(asset) => (StatusCode::OK, Some(asset)),
                None => (StatusCode::NOT_FOUND, resolver.get("/404.html".to_owned())),
            };
            if std::env::var_os("TRINETRA_SPIKE_TRACE").is_some() {
                let mime = asset.as_ref().map(|a| a.mime_type.as_str()).unwrap_or("-");
                eprintln!("protocol {} -> {} {}", request.uri().path(), status.as_u16(), mime);
            }
            let (body, mime) = asset
                .map(|asset| (Cow::Owned(asset.bytes), asset.mime_type))
                .unwrap_or((Cow::Borrowed(&b"not found"[..]), "text/plain".to_owned()));
            Response::builder()
                .status(status)
                .header(header::CONTENT_TYPE, mime)
                .header(header::CONTENT_SECURITY_POLICY, csp.as_str())
                .header(header::X_CONTENT_TYPE_OPTIONS, "nosniff")
                .body(body)
                .expect("static response headers are valid")
        })
        .invoke_handler(tauri::generate_handler![
            bridge::token_get,
            bridge::token_set,
            bridge::token_clear,
            bridge::open_evidence_file,
            bridge::app_info,
            bridge::spike_forbidden,
        ])
        .setup(|app| {
            let start = protocol::start_path(std::env::var("TRINETRA_START_PATH").ok().as_deref());
            WebviewWindowBuilder::new(app, "main", WebviewUrl::CustomProtocol(app_url(&start)))
                .title("Trinetra Spike")
                .inner_size(1440.0, 900.0)
                .on_navigation(protocol::is_app_url)
                .on_new_window(|_url, _features| NewWindowResponse::Deny)
                .build()?;

            if let Ok(run_id) = std::env::var("TRINETRA_UPDATE_RUN") {
                tauri::async_runtime::spawn(update::check_and_report(app.handle().clone(), run_id));
            }

            let handle = app.handle().clone();
            app.deep_link().on_open_url(move |event| {
                for url in event.urls() {
                    open_deep_link(&handle, &url);
                }
            });
            if let Ok(Some(urls)) = app.deep_link().get_current() {
                for url in urls {
                    open_deep_link(app.handle(), &url);
                }
            }
            Ok(())
        })
        .run(context)
        .expect("error while running the Trinetra spike");
}
