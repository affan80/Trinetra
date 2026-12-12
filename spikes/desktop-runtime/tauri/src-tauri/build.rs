fn main() {
    // Declaring the app commands makes each one require a permission (`allow-<command>`), so a command that no
    // capability grants (`spike_forbidden`) is refused even though it is registered.
    let manifest = tauri_build::AppManifest::new().commands(&[
        "token_get",
        "token_set",
        "token_clear",
        "open_evidence_file",
        "app_info",
        "spike_forbidden",
    ]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest)).expect("failed to run tauri-build");
}
