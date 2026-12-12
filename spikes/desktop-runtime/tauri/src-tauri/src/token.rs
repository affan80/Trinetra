//! Token shape validation and keychain storage (service `trinetra`, account = server origin).

pub const MAX_TOKEN_BYTES: usize = 8192;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TokenError {
    Empty,
    TooLong,
    BadShape,
}

/// Accepts a JWT-shaped token: three non-empty base64url segments, at most 8,192 bytes.
pub fn validate(token: &str) -> Result<(), TokenError> {
    if token.is_empty() {
        return Err(TokenError::Empty);
    }
    if token.len() > MAX_TOKEN_BYTES {
        return Err(TokenError::TooLong);
    }
    let segments: Vec<&str> = token.split('.').collect();
    let base64url = |s: &&str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_');
    if segments.len() != 3 || !segments.iter().all(base64url) {
        return Err(TokenError::BadShape);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_three_base64url_segments() {
        assert_eq!(validate("aaa.bbb.ccc"), Ok(()));
        assert_eq!(validate("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.Ab-_9z"), Ok(()));
    }

    #[test]
    fn rejects_wrong_segment_count() {
        assert_eq!(validate("aaa.bbb"), Err(TokenError::BadShape));
        assert_eq!(validate("aaa.bbb.ccc.ddd"), Err(TokenError::BadShape));
        assert_eq!(validate("aaa..ccc"), Err(TokenError::BadShape));
    }

    #[test]
    fn rejects_illegal_characters() {
        assert_eq!(validate("aa+.bbb.ccc"), Err(TokenError::BadShape));
        assert_eq!(validate("aaa.b/b.ccc"), Err(TokenError::BadShape));
        assert_eq!(validate("aaa.bbb.cc="), Err(TokenError::BadShape));
        assert_eq!(validate("aaa.bbb.cc c"), Err(TokenError::BadShape));
        assert_eq!(validate("aaa.bbb.ccé"), Err(TokenError::BadShape));
    }

    #[test]
    fn rejects_empty() {
        assert_eq!(validate(""), Err(TokenError::Empty));
    }

    #[test]
    fn enforces_the_size_cap() {
        let at_cap = format!("aaa.bbb.{}", "c".repeat(MAX_TOKEN_BYTES - 8));
        assert_eq!(at_cap.len(), 8192);
        assert_eq!(validate(&at_cap), Ok(()));
        let over = format!("aaa.bbb.{}", "c".repeat(MAX_TOKEN_BYTES - 7));
        assert_eq!(over.len(), 8193);
        assert_eq!(validate(&over), Err(TokenError::TooLong));
    }
}
