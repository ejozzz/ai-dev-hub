//! Minimal GitLab REST v4 client.
//!
//! Outbound HTTPS only (no listening socket — stays port-free). Auth via the
//! `PRIVATE-TOKEN` header (personal access token). The token is held in memory
//! for the request only and never logged. G0 implements just enough to validate
//! a connection (`GET /user`); later milestones add MRs, discussions, etc.

use serde::Deserialize;

#[derive(Debug, thiserror::Error)]
pub enum GitlabError {
    #[error("no base URL configured")]
    NoBaseUrl,
    #[error("no token available")]
    NoToken,
    #[error("request failed: {0}")]
    Request(String),
    #[error("GitLab returned {status}: {message}")]
    Api { status: u16, message: String },
    #[error("could not parse GitLab response: {0}")]
    Parse(String),
}

/// The authenticated user, as returned by `GET /api/v4/user`.
#[derive(Debug, Clone, Deserialize)]
pub struct GitlabUser {
    pub id: u64,
    pub username: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub avatar_url: Option<String>,
    #[serde(default)]
    pub web_url: Option<String>,
}

/// A GitLab project (subset used by the hub).
#[derive(Debug, Clone, serde::Serialize, Deserialize)]
pub struct GitlabProject {
    pub id: u64,
    pub name: String,
    pub path_with_namespace: String,
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default)]
    pub default_branch: Option<String>,
    #[serde(default)]
    pub web_url: Option<String>,
    #[serde(default)]
    pub last_activity_at: Option<String>,
}

/// Author reference on a merge request.
#[derive(Debug, Clone, serde::Serialize, Deserialize)]
pub struct GitlabAuthor {
    #[serde(default)]
    pub username: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub avatar_url: Option<String>,
}

/// A merge request (subset). `iid` is the per-project internal id used in URLs.
#[derive(Debug, Clone, serde::Serialize, Deserialize)]
pub struct GitlabMergeRequest {
    pub iid: u64,
    pub title: String,
    #[serde(default)]
    pub description: Option<String>,
    pub state: String,
    pub source_branch: String,
    pub target_branch: String,
    #[serde(default)]
    pub author: Option<GitlabAuthor>,
    #[serde(default)]
    pub web_url: Option<String>,
    #[serde(default)]
    pub updated_at: Option<String>,
    #[serde(default)]
    pub created_at: Option<String>,
    #[serde(default)]
    pub draft: bool,
    #[serde(default)]
    pub has_conflicts: bool,
    #[serde(default)]
    pub user_notes_count: u64,
}

/// One changed file within an MR's diff.
#[derive(Debug, Clone, serde::Serialize, Deserialize)]
pub struct GitlabDiffFile {
    pub old_path: String,
    pub new_path: String,
    #[serde(default)]
    pub new_file: bool,
    #[serde(default)]
    pub renamed_file: bool,
    #[serde(default)]
    pub deleted_file: bool,
    /// Unified diff text for this file (may be empty for binary files).
    #[serde(default)]
    pub diff: String,
}

/// A commit (subset) as returned by /repository/commits and inside compare.
#[derive(Debug, Clone, serde::Serialize, Deserialize)]
pub struct GitlabCommit {
    pub id: String,
    pub short_id: String,
    pub title: String,
    #[serde(default)]
    pub author_name: String,
    #[serde(default)]
    pub authored_date: Option<String>,
    #[serde(default)]
    pub committed_date: Option<String>,
    #[serde(default)]
    pub web_url: Option<String>,
}

/// A branch (subset) as returned by /repository/branches.
#[derive(Debug, Clone, serde::Serialize, Deserialize)]
pub struct GitlabBranch {
    pub name: String,
    #[serde(default)]
    pub merged: bool,
    #[serde(default)]
    pub default: bool,
    #[serde(default)]
    pub commit: Option<GitlabCommit>,
}

/// Result of comparing two refs (/repository/compare): the diff files + the
/// commits that are in `to` but not `from`.
#[derive(Debug, Clone, serde::Serialize, Deserialize)]
pub struct GitlabCompareResult {
    #[serde(default)]
    pub commits: Vec<GitlabCommit>,
    #[serde(default)]
    pub diffs: Vec<GitlabDiffFile>,
    /// GitLab sets this true when the diff was too large and was truncated.
    #[serde(default)]
    pub compare_timeout: bool,
}

/// The `changes` payload of an MR (metadata + per-file diffs).
#[derive(Debug, Clone, serde::Serialize, Deserialize)]
pub struct GitlabMrChanges {
    pub iid: u64,
    pub title: String,
    #[serde(default)]
    pub description: Option<String>,
    pub state: String,
    pub source_branch: String,
    pub target_branch: String,
    #[serde(default)]
    pub author: Option<GitlabAuthor>,
    #[serde(default)]
    pub web_url: Option<String>,
    #[serde(default)]
    pub changes: Vec<GitlabDiffFile>,
}

pub struct GitlabClient {
    http: reqwest::Client,
    base_url: String,
    token: String,
}

impl GitlabClient {
    /// Build a client. `base_url` may include or omit a trailing slash / `/api/v4`.
    pub fn new(base_url: &str, token: &str) -> Result<Self, GitlabError> {
        let base = normalize_base(base_url).ok_or(GitlabError::NoBaseUrl)?;
        if token.trim().is_empty() {
            return Err(GitlabError::NoToken);
        }
        let http = reqwest::Client::builder()
            .user_agent("ai-dev-hub")
            .timeout(std::time::Duration::from_secs(20))
            .build()
            .map_err(|e| GitlabError::Request(e.to_string()))?;
        Ok(Self { http, base_url: base, token: token.to_string() })
    }

    fn url(&self, path: &str) -> String {
        format!("{}/api/v4/{}", self.base_url, path.trim_start_matches('/'))
    }

    /// GET a JSON resource and deserialize it.
    async fn get_json<T: for<'de> Deserialize<'de>>(&self, path: &str) -> Result<T, GitlabError> {
        let resp = self
            .http
            .get(self.url(path))
            .header("PRIVATE-TOKEN", &self.token)
            .send()
            .await
            .map_err(|e| GitlabError::Request(redact(&e.to_string(), &self.token)))?;

        let status = resp.status();
        if !status.is_success() {
            let body = resp.text().await.unwrap_or_default();
            return Err(GitlabError::Api {
                status: status.as_u16(),
                message: friendly_message(status.as_u16(), &body),
            });
        }
        let text = resp
            .text()
            .await
            .map_err(|e| GitlabError::Request(e.to_string()))?;
        serde_json::from_str::<T>(&text).map_err(|e| GitlabError::Parse(e.to_string()))
    }

    /// GET a paginated list resource, following GitLab's `x-next-page` header until
    /// all pages are fetched. `base_path` must already contain any query params
    /// (except `page`); `per_page` is appended. Capped at `max_pages` for safety.
    async fn get_all_pages<T: for<'de> Deserialize<'de>>(
        &self,
        base_path: &str,
        per_page: u32,
        max_pages: u32,
    ) -> Result<Vec<T>, GitlabError> {
        let sep = if base_path.contains('?') { '&' } else { '?' };
        let mut out: Vec<T> = Vec::new();
        let mut page: u32 = 1;
        loop {
            let path = format!("{base_path}{sep}per_page={per_page}&page={page}");
            let resp = self
                .http
                .get(self.url(&path))
                .header("PRIVATE-TOKEN", &self.token)
                .send()
                .await
                .map_err(|e| GitlabError::Request(redact(&e.to_string(), &self.token)))?;

            let status = resp.status();
            let next_page = resp
                .headers()
                .get("x-next-page")
                .and_then(|v| v.to_str().ok())
                .and_then(|s| s.trim().parse::<u32>().ok());

            if !status.is_success() {
                let body = resp.text().await.unwrap_or_default();
                return Err(GitlabError::Api {
                    status: status.as_u16(),
                    message: friendly_message(status.as_u16(), &body),
                });
            }
            let text = resp.text().await.map_err(|e| GitlabError::Request(e.to_string()))?;
            let mut batch: Vec<T> =
                serde_json::from_str(&text).map_err(|e| GitlabError::Parse(e.to_string()))?;
            out.append(&mut batch);

            match next_page {
                Some(n) if n > page && page < max_pages => page = n,
                _ => break,
            }
        }
        Ok(out)
    }

    /// Validate the connection: returns the authenticated user (`GET /user`).
    pub async fn current_user(&self) -> Result<GitlabUser, GitlabError> {
        self.get_json::<GitlabUser>("user").await
    }

    /// List projects the user is a member of, optionally filtered by `search`.
    /// Ordered by most recent activity; capped to a reasonable page for the picker.
    pub async fn list_projects(&self, search: Option<&str>) -> Result<Vec<GitlabProject>, GitlabError> {
        let mut path = String::from(
            "projects?membership=true&order_by=last_activity_at&per_page=50&simple=true",
        );
        if let Some(q) = search {
            let q = q.trim();
            if !q.is_empty() {
                path.push_str("&search=");
                path.push_str(&encode(q));
            }
        }
        self.get_json::<Vec<GitlabProject>>(&path).await
    }

    /// List merge requests for a project. `state` is one of
    /// opened | closed | merged | all.
    pub async fn list_merge_requests(
        &self,
        project_id: u64,
        state: &str,
    ) -> Result<Vec<GitlabMergeRequest>, GitlabError> {
        let state = match state {
            "opened" | "closed" | "merged" | "all" => state,
            _ => "opened",
        };
        let path = format!(
            "projects/{project_id}/merge_requests?state={state}&order_by=updated_at&per_page=50"
        );
        self.get_json::<Vec<GitlabMergeRequest>>(&path).await
    }

    /// Get a single merge request by its per-project internal id (iid).
    pub async fn get_merge_request(
        &self,
        project_id: u64,
        iid: u64,
    ) -> Result<GitlabMergeRequest, GitlabError> {
        let path = format!("projects/{project_id}/merge_requests/{iid}");
        self.get_json::<GitlabMergeRequest>(&path).await
    }

    /// Get an MR's changes (metadata + per-file unified diffs).
    pub async fn get_merge_request_changes(
        &self,
        project_id: u64,
        iid: u64,
    ) -> Result<GitlabMrChanges, GitlabError> {
        let path = format!("projects/{project_id}/merge_requests/{iid}/changes");
        self.get_json::<GitlabMrChanges>(&path).await
    }

    /// List branches for a project. With no `search`, fetches ALL pages so the
    /// full branch list is browsable/scrollable (GitLab paginates branches). With
    /// a `search`, narrows server-side (single page is plenty for a query).
    pub async fn list_branches(
        &self,
        project_id: u64,
        search: Option<&str>,
    ) -> Result<Vec<GitlabBranch>, GitlabError> {
        let base = format!("projects/{project_id}/repository/branches");
        match search.map(|s| s.trim()).filter(|s| !s.is_empty()) {
            Some(q) => {
                let path = format!("{base}?search={}", encode(q));
                // one page of matches is enough for a search
                self.get_json::<Vec<GitlabBranch>>(&format!("{path}&per_page=100")).await
            }
            None => {
                // fetch every page (cap 50 pages * 100 = 5000 branches) so the
                // dropdown can scroll the whole list.
                self.get_all_pages::<GitlabBranch>(&base, 100, 50).await
            }
        }
    }

    /// List commits on a ref (branch/tag/sha).
    pub async fn list_commits(
        &self,
        project_id: u64,
        ref_name: &str,
        per_page: u32,
    ) -> Result<Vec<GitlabCommit>, GitlabError> {
        let per = per_page.clamp(1, 100);
        let path = format!(
            "projects/{project_id}/repository/commits?ref_name={}&per_page={per}",
            encode(ref_name)
        );
        self.get_json::<Vec<GitlabCommit>>(&path).await
    }

    /// Compare two refs: returns commits in `to` not in `from`, plus file diffs.
    pub async fn compare_refs(
        &self,
        project_id: u64,
        from: &str,
        to: &str,
    ) -> Result<GitlabCompareResult, GitlabError> {
        let path = format!(
            "projects/{project_id}/repository/compare?from={}&to={}",
            encode(from),
            encode(to)
        );
        self.get_json::<GitlabCompareResult>(&path).await
    }
}

/// Minimal percent-encoding for query values (space, & and other reserved chars).
fn encode(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for b in s.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                out.push(b as char)
            }
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

/// Normalize a user-entered base URL: trim, add https:// if missing a scheme,
/// strip a trailing slash and a trailing `/api/v4` if the user pasted it.
fn normalize_base(raw: &str) -> Option<String> {
    let mut s = raw.trim().to_string();
    if s.is_empty() {
        return None;
    }
    if !s.starts_with("http://") && !s.starts_with("https://") {
        s = format!("https://{s}");
    }
    s = s.trim_end_matches('/').to_string();
    if let Some(stripped) = s.strip_suffix("/api/v4") {
        s = stripped.trim_end_matches('/').to_string();
    }
    Some(s)
}

/// Turn common HTTP statuses into actionable messages.
fn friendly_message(status: u16, body: &str) -> String {
    match status {
        401 => "Unauthorized — check the personal access token (needs `api` or `read_api` scope).".into(),
        403 => "Forbidden — the token lacks permission for this action.".into(),
        404 => "Not found — check the base URL points at your GitLab server.".into(),
        _ => {
            // include a short slice of the body for context, but keep it small
            let snippet: String = body.chars().take(160).collect();
            if snippet.trim().is_empty() {
                format!("HTTP {status}")
            } else {
                format!("HTTP {status}: {snippet}")
            }
        }
    }
}

/// Defensive: never let a token leak into an error string.
fn redact(msg: &str, token: &str) -> String {
    if token.is_empty() {
        msg.to_string()
    } else {
        msg.replace(token, "***")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalize_adds_scheme_and_trims() {
        assert_eq!(normalize_base("gitlab.co/"), Some("https://gitlab.co".into()));
        assert_eq!(normalize_base("https://g.co/api/v4"), Some("https://g.co".into()));
        assert_eq!(normalize_base("  http://x.local  "), Some("http://x.local".into()));
        assert_eq!(normalize_base(""), None);
    }

    #[test]
    fn client_requires_token() {
        assert!(matches!(GitlabClient::new("https://g.co", ""), Err(GitlabError::NoToken)));
    }

    #[test]
    fn redact_hides_token() {
        assert_eq!(redact("err with secret123", "secret123"), "err with ***");
    }

    #[test]
    fn friendly_401() {
        assert!(friendly_message(401, "").contains("token"));
    }

    #[test]
    fn encode_escapes_reserved() {
        assert_eq!(encode("a b&c"), "a%20b%26c");
        assert_eq!(encode("plain-name_1.0~"), "plain-name_1.0~");
    }
}
