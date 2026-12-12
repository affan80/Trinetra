//! Deep-link validation. Only `trinetra://incident/<uuid>` with an optional `?location=<uuid>` is accepted;
//! everything else is rejected here, in Rust, before anything reaches web content.

use uuid::Uuid;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppRoute {
    pub incident: Uuid,
    pub location: Option<Uuid>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DeepLinkError {
    TooLong,
    BadPrefix,
    BadId,
    BadQuery,
}

const PREFIX: &str = "trinetra://incident/";
const MAX_LEN: usize = 2048;

/// Strict canonical form: 36 ASCII characters, hyphens at 8, 13, 18 and 23, hex elsewhere.
fn hyphenated_uuid(text: &str) -> Option<Uuid> {
    let bytes = text.as_bytes();
    let shaped = bytes.len() == 36
        && bytes.iter().enumerate().all(|(i, b)| match i {
            8 | 13 | 18 | 23 => *b == b'-',
            _ => b.is_ascii_hexdigit(),
        });
    if shaped { Uuid::parse_str(text).ok() } else { None }
}

/// Accepts only `trinetra://incident/<uuid>` and `trinetra://incident/<uuid>?location=<uuid>`.
pub fn parse(url: &str) -> Result<AppRoute, DeepLinkError> {
    if url.len() > MAX_LEN {
        return Err(DeepLinkError::TooLong);
    }
    let rest = url.strip_prefix(PREFIX).ok_or(DeepLinkError::BadPrefix)?;
    let (id, query) = match rest.split_once('?') {
        Some((id, query)) => (id, Some(query)),
        None => (rest, None),
    };
    let incident = hyphenated_uuid(id).ok_or(DeepLinkError::BadId)?;
    let location = match query {
        None => None,
        Some(query) => {
            let value = query.strip_prefix("location=").ok_or(DeepLinkError::BadQuery)?;
            Some(hyphenated_uuid(value).ok_or(DeepLinkError::BadQuery)?)
        }
    };
    Ok(AppRoute { incident, location })
}

impl AppRoute {
    /// The app path to open: `/incidents/<uuid>/`, plus `?location=<uuid>` when present.
    pub fn path(&self) -> String {
        match self.location {
            Some(location) => format!("/incidents/{}/?location={}", self.incident, location),
            None => format!("/incidents/{}/", self.incident),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "3f1c9a52-7b1e-4c0d-9a55-0e1f2a3b4c5d";
    const LOC: &str = "0a1b2c3d-4e5f-4061-8a7b-9c0d1e2f3a4b";

    #[test]
    fn accepts_incident() {
        let route = parse(&format!("trinetra://incident/{ID}")).unwrap();
        assert_eq!(route.incident.to_string(), ID);
        assert_eq!(route.location, None);
        assert_eq!(route.path(), format!("/incidents/{ID}/"));
    }

    #[test]
    fn accepts_incident_with_location() {
        let route = parse(&format!("trinetra://incident/{ID}?location={LOC}")).unwrap();
        assert_eq!(route.location.unwrap().to_string(), LOC);
        assert_eq!(route.path(), format!("/incidents/{ID}/?location={LOC}"));
    }

    #[test]
    fn accepts_uppercase_hex_uuid_and_normalises_it() {
        let route = parse(&format!("trinetra://incident/{}", ID.to_uppercase())).unwrap();
        assert_eq!(route.path(), format!("/incidents/{ID}/"));
    }

    fn rejected(url: &str) {
        assert!(parse(url).is_err(), "accepted {url:?}");
    }

    #[test]
    fn rejects_bad_ids_and_shapes() {
        rejected("trinetra://incident/not-a-uuid");
        rejected("trinetra://incident/..");
        rejected(&format!("trinetra://incident/../{ID}"));
        rejected(&format!("trinetra://incident/{ID}/.."));
        rejected(&format!("trinetra://incident/{ID}/extra"));
        rejected(&format!("trinetra://incident/{ID}/"));
        rejected(&format!("trinetra://incident/{ID}?location={LOC}&x=1"));
        rejected(&format!("trinetra://incident/{ID}?x=1"));
        rejected(&format!("trinetra://incident/{ID}?location=nope"));
        rejected(&format!("trinetra://incident/{ID}?location="));
        rejected(&format!("trinetra://incident/{ID}#frag"));
        // non-hyphenated and braced UUID forms
        rejected(&format!("trinetra://incident/{}", ID.replace('-', "")));
        rejected(&format!("trinetra://incident/{{{ID}}}"));
    }

    #[test]
    fn rejects_other_schemes() {
        rejected(&format!("http://incident/{ID}"));
        rejected(&format!("file:///incident/{ID}"));
        rejected("javascript:alert(1)");
        rejected(&format!("TRINETRA://incident/{ID}"));
        rejected(&format!("trinetra:incident/{ID}"));
    }

    #[test]
    fn rejects_encoding_tricks_and_size() {
        rejected(&format!("trinetra://incident%2F{ID}"));
        rejected(&format!("trinetra://incident/{}", ID.replace('-', "%2D")));
        rejected(&format!("trinetra://incident/{ID}?location=%2F{LOC}"));
        // Unicode look-alike: fullwidth digit three
        rejected(&format!("trinetra://incident/\u{FF13}{}", &ID[1..]));
        rejected(&format!("trinetra://incident/{ID}{}", "a".repeat(10_000 - 56)));
        rejected(&"a".repeat(10_000));
        rejected("");
        rejected("trinetra://evidence/EV-ABC");
    }
}
