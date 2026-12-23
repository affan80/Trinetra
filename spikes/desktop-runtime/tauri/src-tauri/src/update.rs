//! Startup update check for the spike's update tests (#32). Runs only when TRINETRA_UPDATE_RUN is set, so normal
//! and measured launches make no update request. The outcome goes to the spike report sink as `kind: "perf"`.
use serde_json::{json, Value};
use tauri::AppHandle;
use tauri_plugin_updater::{Error, UpdaterExt};

/// Short, stable name for an updater failure; the update checks match on it.
pub fn failure_kind(error: &Error) -> &'static str {
    match error {
        Error::Minisign(_) | Error::Base64(_) => "signature",
        Error::Reqwest(_) | Error::Network(_) => "download",
        Error::Io(_) => "install",
        _ => "other",
    }
}

pub async fn check_and_report(app: AppHandle, run_id: String) {
    let version = app.package_info().version.to_string();
    report(&run_id, json!({ "event": "update", "phase": "start", "version": version })).await;
    let result = match app.updater() {
        Err(error) => failed(&error),
        Ok(updater) => match updater.check().await {
            Err(error) => failed(&error),
            Ok(None) => json!({ "event": "update", "phase": "result", "outcome": "none" }),
            Ok(Some(update)) => {
                let to = update.version.clone();
                match update.download_and_install(|_, _| {}, || {}).await {
                    Ok(()) => json!({ "event": "update", "phase": "result", "outcome": "installed", "to": to }),
                    Err(error) => failed(&error),
                }
            }
        },
    };
    report(&run_id, result).await;
}

fn failed(error: &Error) -> Value {
    let kind = failure_kind(error);
    let message = if kind == "signature" { format!("signature: {error}") } else { error.to_string() };
    json!({ "event": "update", "phase": "result", "outcome": "error", "kind": kind, "error": message })
}

async fn report(run_id: &str, payload: Value) {
    let body = json!({ "kind": "perf", "run_id": run_id, "payload": payload }).to_string();
    let url = format!("{}/api/v1/spike/report", crate::bridge::server_origin());
    let sent = reqwest::Client::new().post(url).header("Content-Type", "application/json").body(body).send().await;
    if let Err(error) = sent {
        eprintln!("trinetra: update report not sent ({error})");
    }
}
