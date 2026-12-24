//! GitLab module (docs/07-gitlab-interface-plan.md).
//!
//! Hybrid: GitLab REST API (collaboration) + local git (cherry-pick workbench).
//! G0 scope: auth + connection only (token storage, auto-detect, test connection).

pub mod auth;
pub mod api;
pub mod audit;
