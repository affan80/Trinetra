//! Evidence file summary: read and hash in Rust; the path never leaves this module.

use std::fs::File;
use std::io::Read;
use std::path::Path;

use sha2::{Digest, Sha256};

use serde::Serialize;

/// 25 MiB cap for the spike.
pub const EVIDENCE_CAP_BYTES: u64 = 26_214_400;

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct FileSummary {
    pub name: String,
    pub size: u64,
    pub sha256: String,
    pub content_type: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub enum FileError {
    TooLarge,
    NotAFile,
    Unreadable,
}

/// Name, size, SHA-256 and content type of a regular file (symlinks are followed). Reads at most `cap + 1`
/// bytes, so a file that grows past the cap while being read is still refused.
pub fn summarize_file(path: &Path, cap: u64) -> Result<FileSummary, FileError> {
    let target = path.canonicalize().map_err(|_| FileError::Unreadable)?;
    let metadata = target.metadata().map_err(|_| FileError::Unreadable)?;
    if !metadata.is_file() {
        return Err(FileError::NotAFile);
    }
    if metadata.len() > cap {
        return Err(FileError::TooLarge);
    }
    let file = File::open(&target).map_err(|_| FileError::Unreadable)?;
    let mut reader = file.take(cap + 1);
    let mut hasher = Sha256::new();
    let mut size: u64 = 0;
    let mut buffer = [0u8; 64 * 1024];
    loop {
        let read = reader.read(&mut buffer).map_err(|_| FileError::Unreadable)?;
        if read == 0 {
            break;
        }
        size += read as u64;
        if size > cap {
            return Err(FileError::TooLarge);
        }
        hasher.update(&buffer[..read]);
    }
    let name = target
        .file_name()
        .map(|name| name.to_string_lossy().into_owned())
        .ok_or(FileError::NotAFile)?;
    let content_type = mime_guess::from_path(&target)
        .first()
        .map(|mime| mime.essence_str().to_owned())
        .unwrap_or_else(|| "application/octet-stream".to_owned());
    Ok(FileSummary { name, size, sha256: hex::encode(hasher.finalize()), content_type })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::os::unix::fs::{symlink, PermissionsExt};

    const ABC_SHA256: &str = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";

    #[test]
    fn summarizes_a_known_file() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("sample.txt");
        fs::write(&path, b"abc").unwrap();
        let summary = summarize_file(&path, EVIDENCE_CAP_BYTES).unwrap();
        assert_eq!(
            summary,
            FileSummary {
                name: "sample.txt".into(),
                size: 3,
                sha256: ABC_SHA256.into(),
                content_type: "text/plain".into(),
            }
        );
    }

    #[test]
    fn unknown_extension_is_octet_stream() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("blob.zzqq");
        fs::write(&path, b"abc").unwrap();
        assert_eq!(summarize_file(&path, 10).unwrap().content_type, "application/octet-stream");
    }

    #[test]
    fn a_directory_is_not_a_file() {
        let dir = tempfile::tempdir().unwrap();
        assert_eq!(summarize_file(dir.path(), EVIDENCE_CAP_BYTES), Err(FileError::NotAFile));
    }

    #[test]
    fn cap_is_inclusive_and_one_more_byte_is_too_large() {
        let dir = tempfile::tempdir().unwrap();
        let at_cap = dir.path().join("at-cap.bin");
        fs::write(&at_cap, vec![0u8; 16]).unwrap();
        assert_eq!(summarize_file(&at_cap, 16).unwrap().size, 16);
        let over = dir.path().join("over.bin");
        fs::write(&over, vec![0u8; 17]).unwrap();
        assert_eq!(summarize_file(&over, 16), Err(FileError::TooLarge));
    }

    #[test]
    fn mode_000_is_unreadable() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("locked.txt");
        fs::write(&path, b"abc").unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o000)).unwrap();
        let result = summarize_file(&path, EVIDENCE_CAP_BYTES);
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        assert_eq!(result, Err(FileError::Unreadable));
    }

    #[test]
    fn missing_file_is_unreadable() {
        let dir = tempfile::tempdir().unwrap();
        assert_eq!(
            summarize_file(&dir.path().join("absent"), EVIDENCE_CAP_BYTES),
            Err(FileError::Unreadable)
        );
    }

    #[test]
    fn a_symlink_is_summarized_as_its_target_without_a_path() {
        let dir = tempfile::tempdir().unwrap();
        let target = dir.path().join("target.txt");
        fs::write(&target, b"abc").unwrap();
        let link = dir.path().join("link.bin");
        symlink(&target, &link).unwrap();
        let summary = summarize_file(&link, EVIDENCE_CAP_BYTES).unwrap();
        assert_eq!(summary.name, "target.txt");
        assert_eq!(summary.size, 3);
        assert_eq!(summary.sha256, ABC_SHA256);
        assert_eq!(summary.content_type, "text/plain");

        let json = serde_json::to_value(&summary).unwrap();
        let mut keys: Vec<_> = json.as_object().unwrap().keys().cloned().collect();
        keys.sort();
        assert_eq!(keys, ["content_type", "name", "sha256", "size"]);
        let text = json.to_string();
        assert!(!text.contains(dir.path().to_str().unwrap()), "path leaked: {text}");
    }
}
