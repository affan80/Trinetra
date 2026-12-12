//! The five commands web content may call (plus one decoy that is registered but never granted).
//! Errors are short codes: no paths, keychain details or token material reach web content.

use serde::Serialize;
use tauri::AppHandle;
use tauri_plugin_dialog::DialogExt;

use crate::files::{summarize_file, FileSummary, EVIDENCE_CAP_BYTES};
use crate::token;

/// Keychain item: service `trinetra`, account = the build-time server origin.
pub const KEYCHAIN_SERVICE: &str = "trinetra";

pub fn server_origin() -> &'static str {
    option_env!("TRINETRA_SERVER_ORIGIN").unwrap_or(crate::protocol::DEFAULT_SERVER_ORIGIN)
}

fn entry() -> Result<keyring::Entry, String> {
    keyring::Entry::new(KEYCHAIN_SERVICE, server_origin()).map_err(|_| "keychain_unavailable".to_owned())
}

#[tauri::command]
pub fn token_get() -> Result<Option<String>, String> {
    match entry()?.get_password() {
        Ok(token) => Ok(Some(token)),
        Err(keyring::Error::NoEntry) => Ok(None),
        Err(_) => Err("keychain_error".to_owned()),
    }
}

#[tauri::command]
pub fn token_set(token: String) -> Result<(), String> {
    token::validate(&token).map_err(|_| "invalid_token".to_owned())?;
    entry()?.set_password(&token).map_err(|_| "keychain_error".to_owned())
}

#[tauri::command]
pub fn token_clear() -> Result<(), String> {
    match entry()?.delete_credential() {
        Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
        Err(_) => Err("keychain_error".to_owned()),
    }
}

/// Native open dialog; the file is read and hashed here. `None` when the user cancels.
#[tauri::command]
pub async fn open_evidence_file(app: AppHandle) -> Result<Option<FileSummary>, String> {
    let Some(picked) = app.dialog().file().blocking_pick_file() else { return Ok(None) };
    let path = picked.into_path().map_err(|_| "unsupported_location".to_owned())?;
    summarize_file(&path, EVIDENCE_CAP_BYTES)
        .map(Some)
        .map_err(|error| format!("{error:?}").to_lowercase())
}

#[derive(Serialize)]
pub struct AppInfo {
    pub version: String,
    pub os: &'static str,
    pub arch: &'static str,
}

#[tauri::command]
pub fn app_info(app: AppHandle) -> AppInfo {
    AppInfo { version: app.package_info().version.to_string(), os: std::env::consts::OS, arch: std::env::consts::ARCH }
}

/// Registered so the probe can prove an ungranted app command is refused. Never granted to any capability.
#[tauri::command]
pub fn spike_forbidden() -> &'static str {
    "spike_forbidden must never be reachable"
}
