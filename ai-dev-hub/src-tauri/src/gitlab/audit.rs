//! Release Audit engine — READ-ONLY git analysis for a release lead.
//!
//! Given approved ticket numbers, a source ref (e.g. release/uat) and a target ref
//! (e.g. release/prod) on a local clone, report per ticket/commit whether the change
//! is already PRESENT on target (patch-id equivalence, robust across cherry-picks)
//! or MISSING, which tickets have NO commits at all, and flag Liquibase/binary risk.
//!
//! Only inspection commands are used: `git merge-base`, `git log`, `git show`,
//! `git patch-id`, `git diff-tree`, `git rev-list`, `git rev-parse`. NEVER commit,
//! merge, cherry-pick, checkout, reset or push. Validated against real my-backend data.

use std::process::Command;

use serde::Serialize;

/// Run a git command in `repo`, returning stdout as UTF-8 (lossy) or "" on failure.
fn git(repo: &str, args: &[&str]) -> String {
    let mut cmd = Command::new("git");
    cmd.arg("-C").arg(repo).args(args);
    hide_window(&mut cmd);
    match cmd.output() {
        Ok(o) if o.status.success() => String::from_utf8_lossy(&o.stdout).into_owned(),
        _ => String::new(),
    }
}

/// Run a git command returning raw bytes (for pipelines that mustn't decode).
fn git_bytes(repo: &str, args: &[&str]) -> Option<Vec<u8>> {
    let mut cmd = Command::new("git");
    cmd.arg("-C").arg(repo).args(args);
    hide_window(&mut cmd);
    match cmd.output() {
        Ok(o) if o.status.success() => Some(o.stdout),
        _ => None,
    }
}

#[cfg(windows)]
fn hide_window(cmd: &mut Command) {
    use std::os::windows::process::CommandExt as _;
    cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
}
#[cfg(not(windows))]
fn hide_window(_cmd: &mut Command) {}

/// patch-id of a commit's DIFF: `git show <sha> | git patch-id --stable`.
/// Byte-only pipeline so binary/non-UTF8 diffs never crash. Stable across
/// cherry-pick/rebase (different SHA, same change → same patch-id).
fn commit_patch_id(repo: &str, sha: &str) -> Option<String> {
    let show = git_bytes(repo, &["show", sha])?;
    if show.is_empty() {
        return None;
    }
    let mut cmd = Command::new("git");
    cmd.arg("-C").arg(repo).args(["patch-id", "--stable"]);
    cmd.stdin(std::process::Stdio::piped());
    cmd.stdout(std::process::Stdio::piped());
    hide_window(&mut cmd);
    let mut child = cmd.spawn().ok()?;
    {
        use std::io::Write;
        child.stdin.take()?.write_all(&show).ok()?;
    }
    let out = child.wait_with_output().ok()?;
    let text = String::from_utf8_lossy(&out.stdout);
    text.split_whitespace().next().map(|s| s.to_string())
}

const LIQUIBASE_HINTS: [&str; 4] = ["master.xml", "app-changelog.xml", "/liquibase/", "changelog"];
const BINARY_EXTS: [&str; 9] =
    [".docx", ".rtf", ".xlsx", ".pdf", ".jar", ".zip", ".png", ".jpg", ".class"];

/// If a commit subject is a merge/cherry-pick wrapper (e.g. "Merge branch ...",
/// "cherry picked from ..."), find a more meaningful line from the commit body —
/// the actual fix description devs wrote. Falls back to the original subject.
fn clean_subject(repo: &str, sha: &str, subject: &str) -> String {
    let s = subject.trim();
    let is_wrapper = s.starts_with("Merge branch")
        || s.starts_with("Merge remote")
        || s.to_lowercase().contains("cherry pick")
        || s.to_lowercase().contains("cherry-pick");
    if !is_wrapper {
        return s.to_string();
    }
    // read the full body and pick the first line that looks like a real message
    let body = git(repo, &["log", "-1", "--pretty=format:%B", sha]);
    for line in body.lines().map(str::trim) {
        if line.is_empty() {
            continue;
        }
        let low = line.to_lowercase();
        if low.starts_with("merge branch")
            || low.starts_with("merge remote")
            || low.starts_with("see merge request")
            || low.starts_with("(cherry picked")
            || low.starts_with("co-authored-by")
        {
            continue;
        }
        // a plausible real description (often the PFMFVF_... line)
        return line.to_string();
    }
    s.to_string()
}

fn classify(files: &[String]) -> Vec<String> {
    let mut flags = Vec::new();
    let lc: Vec<String> = files.iter().map(|f| f.to_lowercase()).collect();
    if lc.iter().any(|f| LIQUIBASE_HINTS.iter().any(|h| f.contains(h))) {
        flags.push("LIQUIBASE".to_string());
    }
    if lc.iter().any(|f| BINARY_EXTS.iter().any(|e| f.ends_with(e))) {
        flags.push("BINARY".to_string());
    }
    flags
}

#[derive(Debug, Clone, Serialize)]
pub struct AuditCommit {
    pub sha: String,
    pub subject: String,
    pub date: String,
    pub author: String,
    pub files: Vec<String>,
    pub flags: Vec<String>,
    pub present: bool,
    pub present_as: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct AuditTicket {
    pub ticket: String,
    pub found: bool,
    pub missing_count: u32,
    pub present_count: u32,
    /// Verdict for the release board:
    /// "ready"       — all its changes are MISSING on target and safe to promote
    /// "partial"     — some changes present, some missing (inconsistent — investigate)
    /// "already_done"— all its changes are already on target (nothing to do)
    /// "not_found"   — no commits reference this ticket on source
    pub verdict: String,
    /// "none" | "liquibase" | "binary" | "liquibase+binary" — highest risk in the ticket.
    pub risk: String,
    pub commits: Vec<AuditCommit>,
}

#[derive(Debug, Clone, Serialize)]
pub struct ReleaseAuditResult {
    pub source: String,
    pub target: String,
    pub merge_base: Option<String>,
    /// Warning if the local source/target is behind its origin counterpart.
    pub staleness: Vec<String>,
    pub tickets: Vec<AuditTicket>,
    pub total_missing: u32,
    pub not_found: Vec<String>,
    /// Overall gate: "go" (all accounted for, no blockers), "review" (risk or
    /// partial states need a human look), "no_go" (tickets not found on source).
    pub gate: String,
    /// One-line human summary of the gate decision.
    pub gate_reason: String,
    /// Counts for the board header.
    pub ready_count: u32,
    pub partial_count: u32,
    pub already_done_count: u32,
    pub risk_count: u32,
}

/// Verify a ref exists in the repo.
fn ref_exists(repo: &str, r: &str) -> bool {
    !git(repo, &["rev-parse", "--verify", "--quiet", r]).trim().is_empty()
}

/// If `origin/<ref>` exists and is ahead of the local ref, warn.
fn staleness_warning(repo: &str, r: &str) -> Option<String> {
    let origin = format!("origin/{r}");
    if !ref_exists(repo, &origin) {
        return None;
    }
    // commits on origin not on local
    let behind = git(repo, &["rev-list", "--count", &format!("{r}..{origin}")])
        .trim()
        .parse::<u32>()
        .unwrap_or(0);
    if behind > 0 {
        Some(format!(
            "Local '{r}' is {behind} commit(s) behind '{origin}'. Fetch to audit against the latest."
        ))
    } else {
        None
    }
}

/// Commits on `source` (since merge-base with target) referencing `ticket`.
/// Non-merge commits, de-duplicated by patch-id (same change picked multiple
/// times collapses to one logical entry).
fn ticket_commits(repo: &str, source: &str, base: &str, ticket: &str) -> Vec<AuditCommit> {
    let range = if base.is_empty() {
        source.to_string()
    } else {
        format!("{base}..{source}")
    };
    // \x1f-separated fields: sha, subject, date, author
    let fmt = "%H%x1f%s%x1f%ad%x1f%an";
    let raw = git(
        repo,
        &[
            "log",
            &range,
            "--no-merges",
            &format!("--grep={ticket}"),
            "--regexp-ignore-case",
            "--date=short",
            &format!("--pretty=format:{fmt}"),
        ],
    );

    let mut commits = Vec::new();
    let mut seen: std::collections::HashSet<String> = std::collections::HashSet::new();
    for line in raw.lines() {
        if line.trim().is_empty() {
            continue;
        }
        let parts: Vec<&str> = line.split('\u{1f}').collect();
        if parts.len() < 4 {
            continue;
        }
        let (sha, subj, date, author) = (parts[0], parts[1], parts[2], parts[3]);
        // If the subject is a merge/cherry-pick wrapper, prefer a meaningful line
        // from the commit body (the real fix description) for the board.
        let subj = clean_subject(repo, sha, subj);
        let subj = subj.as_str();
        let pid = commit_patch_id(repo, sha);
        if let Some(ref p) = pid {
            if seen.contains(p) {
                continue;
            }
            seen.insert(p.clone());
        }
        let files: Vec<String> = git(
            repo,
            &["diff-tree", "--no-commit-id", "--name-only", "-r", sha],
        )
        .lines()
        .filter(|l| !l.trim().is_empty())
        .map(|l| l.to_string())
        .collect();
        let flags = classify(&files);
        commits.push(AuditCommit {
            sha: sha.chars().take(9).collect(),
            subject: subj.to_string(),
            date: date.to_string(),
            author: author.to_string(),
            files,
            flags,
            present: false,
            present_as: None,
        });
    }
    // stash patch-ids alongside via a parallel pass would be cleaner, but we
    // recompute in the caller against the target set; keep it simple + correct.
    commits
}

/// All patch-ids present on `target` since merge-base -> {patch_id: sha}.
fn target_patch_ids(
    repo: &str,
    target: &str,
    base: &str,
) -> std::collections::HashMap<String, String> {
    let range = if base.is_empty() {
        target.to_string()
    } else {
        format!("{base}..{target}")
    };
    let shas = git(repo, &["rev-list", &range]);
    let mut map = std::collections::HashMap::new();
    for sha in shas.split_whitespace() {
        if let Some(pid) = commit_patch_id(repo, sha) {
            map.entry(pid).or_insert_with(|| sha.chars().take(9).collect());
        }
    }
    map
}

/// Run the full read-only release audit.
pub fn run_audit(
    repo: &str,
    source: &str,
    target: &str,
    tickets: &[String],
) -> Result<ReleaseAuditResult, String> {
    if !ref_exists(repo, source) {
        return Err(format!("source ref '{source}' not found in the repo."));
    }
    if !ref_exists(repo, target) {
        return Err(format!("target ref '{target}' not found in the repo."));
    }

    let merge_base = {
        let mb = git(repo, &["merge-base", source, target]);
        let mb = mb.trim().to_string();
        if mb.is_empty() { None } else { Some(mb) }
    };
    let base = merge_base.clone().unwrap_or_default();

    let mut staleness = Vec::new();
    if let Some(w) = staleness_warning(repo, source) {
        staleness.push(w);
    }
    if let Some(w) = staleness_warning(repo, target) {
        staleness.push(w);
    }

    let tgt_ids = target_patch_ids(repo, target, &base);

    let mut out_tickets = Vec::new();
    let mut not_found = Vec::new();
    let mut total_missing = 0u32;

    for ticket in tickets {
        let ticket = ticket.trim();
        if ticket.is_empty() {
            continue;
        }
        let mut commits = ticket_commits(repo, source, &base, ticket);
        if commits.is_empty() {
            not_found.push(ticket.to_string());
            out_tickets.push(AuditTicket {
                ticket: ticket.to_string(),
                found: false,
                missing_count: 0,
                present_count: 0,
                verdict: "not_found".to_string(),
                risk: "none".to_string(),
                commits: Vec::new(),
            });
            continue;
        }
        let mut missing = 0u32;
        let mut present = 0u32;
        for c in commits.iter_mut() {
            // recompute patch-id for the present/missing check (source SHA)
            let full_sha = git(repo, &["rev-parse", &c.sha]);
            let sha_for_pid = if full_sha.trim().is_empty() { c.sha.clone() } else { full_sha.trim().to_string() };
            if let Some(pid) = commit_patch_id(repo, &sha_for_pid) {
                if let Some(tsha) = tgt_ids.get(&pid) {
                    c.present = true;
                    c.present_as = Some(tsha.clone());
                }
            }
            if c.present {
                present += 1;
            } else {
                missing += 1;
                total_missing += 1;
            }
        }
        // verdict from present/missing mix
        let verdict = if missing > 0 && present == 0 {
            "ready" // nothing on target yet — clean to promote
        } else if missing == 0 {
            "already_done" // fully on target
        } else {
            "partial" // mixed — needs investigation
        };
        // risk from the flags across the ticket's (still-relevant) commits
        let has_liq = commits.iter().any(|c| c.flags.iter().any(|f| f == "LIQUIBASE"));
        let has_bin = commits.iter().any(|c| c.flags.iter().any(|f| f == "BINARY"));
        let risk = match (has_liq, has_bin) {
            (true, true) => "liquibase+binary",
            (true, false) => "liquibase",
            (false, true) => "binary",
            (false, false) => "none",
        };
        out_tickets.push(AuditTicket {
            ticket: ticket.to_string(),
            found: true,
            missing_count: missing,
            present_count: present,
            verdict: verdict.to_string(),
            risk: risk.to_string(),
            commits,
        });
    }

    // aggregate board counts
    let ready_count = out_tickets.iter().filter(|t| t.verdict == "ready").count() as u32;
    let partial_count = out_tickets.iter().filter(|t| t.verdict == "partial").count() as u32;
    let already_done_count =
        out_tickets.iter().filter(|t| t.verdict == "already_done").count() as u32;
    let risk_count = out_tickets.iter().filter(|t| t.found && t.risk != "none").count() as u32;

    // overall gate
    let (gate, gate_reason) = if !not_found.is_empty() {
        (
            "no_go",
            format!(
                "{} ticket(s) have no commits on source — verify before releasing.",
                not_found.len()
            ),
        )
    } else if partial_count > 0 {
        (
            "review",
            format!(
                "{} ticket(s) are partially on target — investigate the inconsistency.",
                partial_count
            ),
        )
    } else if risk_count > 0 {
        (
            "review",
            format!(
                "{} ticket(s) touch Liquibase/binary files — review the ordered plan before promoting.",
                risk_count
            ),
        )
    } else {
        (
            "go",
            "All tickets accounted for and clean to promote.".to_string(),
        )
    };

    Ok(ReleaseAuditResult {
        source: source.to_string(),
        target: target.to_string(),
        merge_base,
        staleness,
        tickets: out_tickets,
        total_missing,
        not_found,
        gate: gate.to_string(),
        gate_reason,
        ready_count,
        partial_count,
        already_done_count,
        risk_count,
    })
}

/// List local + remote branches of a repo (for source/target pickers).
pub fn list_branches(repo: &str) -> Vec<String> {
    let mut out = Vec::new();
    // local branches
    for l in git(repo, &["branch", "--format=%(refname:short)"]).lines() {
        let b = l.trim();
        if !b.is_empty() {
            out.push(b.to_string());
        }
    }
    // remote branches (origin/...), skip HEAD pointer
    for l in git(repo, &["branch", "-r", "--format=%(refname:short)"]).lines() {
        let b = l.trim();
        if !b.is_empty() && !b.contains("->") {
            out.push(b.to_string());
        }
    }
    out.sort();
    out.dedup();
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn classify_flags_liquibase_and_binary() {
        let f = vec![
            "api-service/src/main/resources/config/liquibase/app-changelog.xml".to_string(),
            "common-aspose/template/HF_LetterOffer.docx".to_string(),
        ];
        let flags = classify(&f);
        assert!(flags.contains(&"LIQUIBASE".to_string()));
        assert!(flags.contains(&"BINARY".to_string()));
    }

    #[test]
    fn classify_plain_code_no_flags() {
        let f = vec!["src/main/java/Foo.java".to_string()];
        assert!(classify(&f).is_empty());
    }
}
