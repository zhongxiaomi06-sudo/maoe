use crate::{card::Card, require, valid_id, Result};
use rustix::fs::{fcntl_setfl, OFlags};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    collections::HashSet,
    io::{ErrorKind, Read},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread::sleep,
    time::{Duration, Instant},
};

pub struct Platform {
    pub root: PathBuf,
    cli: PathBuf,
}

#[derive(Deserialize, Serialize)]
pub struct Project {
    pub id: String,
    name: String,
    #[serde(skip_deserializing)]
    pub bound: bool,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Page {
    total: usize,
    page: usize,
    page_size: usize,
    projects: Vec<Project>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Status {
    project_id: String,
    conversation_id: String,
    logged_in: bool,
    unsynced: Changes,
    conflicts: Vec<Value>,
    pending_commit: bool,
}
#[derive(Deserialize)]
struct Changes {
    changed: Vec<String>,
    deleted: Vec<String>,
}

impl Platform {
    pub fn new(root: PathBuf, cli: PathBuf) -> Result<Self> {
        require(
            root.is_absolute()
                && root.is_dir()
                && root
                    .canonicalize()
                    .is_ok_and(|x| x.as_os_str() == root.as_os_str()),
            "ROOT",
        )?;
        require(
            cli.is_absolute()
                && cli.is_file()
                && cli.file_name().is_some_and(|s| s == "interest-card-cli")
                && cli.canonicalize().is_ok_and(|p| !p.starts_with(&root)),
            "CLI_PATH",
        )?;
        Ok(Self { root, cli })
    }
    // The platform CLI owns login. Keep responses bounded, never persist stderr or payloads.
    fn call(&self, cwd: &Path, args: &[&str], seconds: u64) -> Result<Value> {
        let limit = Instant::now() + Duration::from_secs(seconds);
        let mut child = Command::new(&self.cli)
            .current_dir(cwd)
            .env_remove("NODE_OPTIONS")
            .env_remove("NODE_PATH")
            .args(args)
            .arg("--json")
            .stdin(Stdio::null())
            .stderr(Stdio::null())
            .stdout(Stdio::piped())
            .spawn()
            .map_err(|_| "SPAWN")?;
        let result = (|| {
            let mut pipe = child.stdout.take().ok_or("PIPE")?;
            fcntl_setfl(&pipe, OFlags::NONBLOCK).map_err(|_| "PIPE")?;
            let mut bytes = Vec::new();
            let mut chunk = [0u8; 8192];
            loop {
                require(Instant::now() < limit, "TIMEOUT")?;
                match pipe.read(&mut chunk) {
                    Ok(0) => {
                        if let Some(exit) = child.try_wait().map_err(|_| "WAIT")? {
                            require(exit.success(), "CLI_FAILED")?;
                            break;
                        }
                    }
                    Ok(n) => {
                        require(bytes.len() + n <= 8 * 1024 * 1024, "OUTPUT_SIZE")?;
                        bytes.extend_from_slice(&chunk[..n]);
                        continue;
                    }
                    Err(e) if e.kind() == ErrorKind::WouldBlock => (),
                    Err(_) => return Err("PIPE"),
                }
                sleep(Duration::from_millis(25));
            }
            let mut value: Value = serde_json::from_slice(&bytes).map_err(|_| "RESPONSE")?;
            require(
                value["ok"] == true
                    && value["command"] == format!("card-{}", args[0])
                    && value["data"].is_object(),
                "RESPONSE",
            )?;
            Ok(value["data"].take())
        })();
        if result.is_err() {
            let _ = child.kill();
            let _ = child.wait();
        }
        result
    }
    pub fn list(&self) -> Result<Vec<Project>> {
        let mut seen = HashSet::new();
        let mut rows = vec![];
        let mut total = None;
        for idx in 1..=50 {
            if idx > 1 {
                sleep(Duration::from_millis(250));
            }
            let response = self.call(
                &self.root,
                &["list", "--page", &idx.to_string(), "--page-size", "20"],
                25,
            )?;
            let page: Page = serde_json::from_value(response).map_err(|_| "PAGE")?;
            require(
                page.page == idx
                    && page.page_size == 20
                    && page.total <= 1000
                    && total.is_none_or(|n| page.total == n)
                    && page.projects.len() == 20.min(page.total.saturating_sub(rows.len())),
                "PAGINATION",
            )?;
            total = Some(page.total);
            for item in page.projects {
                require(
                    valid_id(&item.id)
                        && seen.insert(item.id.clone())
                        && !item.name.trim().is_empty()
                        && item.name.len() <= 512,
                    "PROJECT",
                )?;
                rows.push(item);
            }
            if rows.len() == page.total {
                return Ok(rows);
            }
        }
        Err("PAGINATION")
    }
    pub fn clean(&self, card: &Card) -> Result<bool> {
        card.revalidate()?;
        let s: Status =
            serde_json::from_value(self.call(&card.dir, &["status"], 45)?).map_err(|_| "STATUS")?;
        require(
            s.project_id == card.id && s.conversation_id == card.conversation && s.logged_in,
            "STATUS",
        )?;
        Ok(s.unsynced.changed.is_empty()
            && s.unsynced.deleted.is_empty()
            && s.conflicts.is_empty()
            && !s.pending_commit)
    }
    pub fn verify(&self, card: &Card) -> Result<Value> {
        require(self.clean(card)?, "UNSYNCED")?;
        card.revalidate()?;
        let response = self.call(&card.dir, &["verify", "--full", "--timeout", "600"], 630)?;
        require(
            response["full"] == true
                && response["conversationId"] == card.conversation
                && response["exitCode"].as_i64() == Some(0)
                && response["status"] == "completed",
            "VERIFY",
        )?;
        require(self.clean(card)?, "UNSYNCED")?;
        Ok(json!({"exitCode":0,"full":true,"target":"sandbox"}))
    }
}
