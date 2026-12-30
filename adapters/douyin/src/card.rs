use crate::{require, Result};
use ring::digest::{digest, SHA256};
use rustix::{
    fs::{flock, openat, renameat, unlinkat, AtFlags, Dir, FileType, FlockOperation, Mode, OFlags},
    io::Errno,
};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    fs::File,
    io::{Read, Write},
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
};

const MAX_SIZE: usize = 256 * 1024;
const ROOTS: [&str; 6] = [
    "src",
    "opencard/src",
    "server/src",
    "closed-domain-server/src",
    "feed",
    "config",
];
fn safe(name: &str) -> bool {
    let lower = name.to_ascii_lowercase();
    !name.is_empty()
        && name.len() <= 200
        && !name.starts_with('.')
        && !name.ends_with(' ')
        && !name
            .chars()
            .any(|c| c.is_control() || matches!(c, '/' | '\\' | ':' | '%'))
        && ![
            "node_modules",
            "credentials",
            "private",
            "secret",
            "password",
            "passwd",
            "apikey",
            "api-key",
            "api_key",
            "id_rsa",
            "auth-config",
        ]
        .iter()
        .any(|bad| lower.contains(bad))
        && !matches!(
            lower.split('.').next(),
            Some(
                "auth"
                    | "token"
                    | "cookie"
                    | "session"
                    | "env"
                    | "key"
                    | "login"
                    | "oauth"
                    | "authentication"
            )
        )
}
fn allowed(path: &str) -> bool {
    path.len() <= 1024
        && ROOTS.iter().any(|root| {
            path.strip_prefix(root)
                .is_some_and(|rest| rest.starts_with('/'))
        })
        && path.split('/').all(safe)
        && path.split('/').count() <= 24
        && matches!(
            path.rsplit('.').next(),
            Some("ts" | "tsx" | "js" | "jsx" | "mjs" | "cjs" | "css" | "scss" | "less" | "json")
        )
}
pub(crate) fn hash(text: &str) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(64);
    for byte in digest(&SHA256, text.as_bytes()).as_ref() {
        s.push(HEX[usize::from(byte >> 4)] as char);
        s.push(HEX[usize::from(byte & 15)] as char);
    }
    s
}
pub(crate) fn enter(dir: &File, path: &str) -> Result<File> {
    let mut at = dir.try_clone().map_err(|_| "DIRECTORY")?;
    for component in path.split('/') {
        at = openat(
            &at,
            component,
            OFlags::DIRECTORY | OFlags::NOFOLLOW | OFlags::RDONLY | OFlags::CLOEXEC,
            Mode::empty(),
        )
        .map_err(|e| {
            if e == Errno::NOENT {
                "MISSING"
            } else {
                "DIRECTORY"
            }
        })?
        .into();
    }
    Ok(at)
}
pub(crate) fn file_at(dir: &File, name: &str) -> Result<String> {
    let f = File::from(
        openat(
            dir,
            name,
            OFlags::RDONLY | OFlags::NONBLOCK | OFlags::CLOEXEC | OFlags::NOFOLLOW,
            Mode::empty(),
        )
        .map_err(|e| if e == Errno::NOENT { "MISSING" } else { "FILE" })?,
    );
    let meta = f.metadata().map_err(|_| "FILE")?;
    require(
        meta.is_file() && meta.nlink() == 1 && meta.len() <= MAX_SIZE as u64,
        "FILE_KIND_OR_SIZE",
    )?;
    let mut text = String::new();
    (&f).take((MAX_SIZE + 1) as u64)
        .read_to_string(&mut text)
        .map_err(|_| "UTF8")?;
    let after = f.metadata().map_err(|_| "FILE")?;
    require(
        after.nlink() == 1
            && meta.len() == text.len() as u64
            && meta.ctime() == after.ctime()
            && meta.ctime_nsec() == after.ctime_nsec(),
        "CHANGED",
    )?;
    validate(&text)?;
    Ok(text)
}
fn validate(text: &str) -> Result<()> {
    require(text.len() <= MAX_SIZE && !text.contains('\0'), "CONTENT")?;
    require(
        ![
            "-----BEGIN PRIVATE KEY",
            "-----BEGIN RSA PRIVATE",
            "-----BEGIN OPENSSH",
            "Bearer sk-",
            "ghp_",
            "github_pat_",
            "sk-proj-",
        ]
        .iter()
        .any(|v| text.contains(v)),
        "SENSITIVE",
    )
}
fn check_json(path: &str, text: &str) -> Result<()> {
    if path.ends_with(".json") {
        serde_json::from_str::<Value>(text).map_err(|_| "JSON")?;
    }
    Ok(())
}
pub struct Card {
    pub id: String,
    pub dir: PathBuf,
    pub conversation: String,
    fd: File,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Edit {
    expected: Value,
    content: String,
}
impl Card {
    pub fn binding(root: &Path, id: &str) -> Result<Self> {
        require(crate::valid_id(id), "ID")?;
        let fd = enter(&File::open(root).map_err(|_| "ROOT")?, id)?;
        let metadata = file_at(&enter(&fd, ".dycard")?, "project.json")?;
        let v: Value = serde_json::from_str(&metadata).map_err(|_| "BINDING")?;
        require(
            v["version"] == 1
                && v["platform"] == "ext"
                && v["projectId"] == id
                && v["remoteRoot"] == "card-app",
            "BINDING",
        )?;
        let conversation = v["conversationId"]
            .as_str()
            .filter(|v| v.starts_with("conv_") && v.ends_with("_ext"))
            .ok_or("BINDING")?
            .to_owned();
        Ok(Card {
            id: id.to_owned(),
            dir: root.join(id),
            conversation,
            fd,
        })
    }
    pub fn locked(root: &Path, id: &str) -> Result<Self> {
        let card = Self::binding(root, id)?;
        flock(&card.fd, FlockOperation::NonBlockingLockExclusive).map_err(|_| "BUSY")?;
        Ok(card)
    }
    pub fn revalidate(&self) -> Result<()> {
        let other = Self::binding(self.dir.parent().ok_or("ROOT")?, &self.id)?;
        let old = self.fd.metadata().map_err(|_| "BINDING")?;
        let new = other.fd.metadata().map_err(|_| "BINDING")?;
        require(
            other.conversation == self.conversation
                && old.dev() == new.dev()
                && old.ino() == new.ino(),
            "BINDING",
        )
    }
    pub fn files(&self) -> Result<Vec<String>> {
        fn walk(
            dir: &File,
            base: &str,
            output: &mut Vec<String>,
            budget: &mut usize,
        ) -> Result<()> {
            require(base.len() <= 1024 && base.split('/').count() < 24, "DEPTH")?;
            let stream = Dir::read_from(dir).map_err(|_| "DIRECTORY")?;
            for row in stream {
                let item = row.map_err(|_| "DIRECTORY")?;
                let name = item.file_name().to_str().map_err(|_| "NAME")?;
                *budget = budget.checked_sub(1).ok_or("TOO_MANY")?;
                if !safe(name) {
                    continue;
                }
                let path = format!("{base}/{name}");
                match item.file_type() {
                    FileType::Directory => walk(&enter(dir, name)?, &path, output, budget)?,
                    FileType::RegularFile => {
                        if allowed(&path) {
                            output.push(path)
                        }
                    }
                    _ => return Err("LINK_OR_SPECIAL"),
                }
            }
            Ok(())
        }
        let mut files = vec![];
        let mut budget = 30000;
        for base in ROOTS {
            match enter(&self.fd, base) {
                Ok(dir) => walk(&dir, base, &mut files, &mut budget)?,
                Err("MISSING") => continue,
                Err(code) => return Err(code),
            }
        }
        files.sort();
        Ok(files)
    }
    pub fn check(&self, sources: bool) -> Result<Value> {
        let files = self.files()?;
        for root in ["src/", "opencard/src/"] {
            require(files.iter().any(|p| p.starts_with(root)), "SURFACE")?;
        }
        let mut total = 0;
        let mut rows = vec![];
        for path in &files {
            let row = self.read(path)?;
            let text = row["content"].as_str().ok_or("CONTENT")?;
            total += text.len();
            require(total <= 12 * 1024 * 1024, "SIZE")?;
            check_json(path, text)?;
            if sources {
                rows.push(row);
            }
        }
        let mut data = json!({"filesChecked":files.len(),"bytes":total});
        if sources {
            data["sources"] = Value::Array(rows);
        }
        Ok(data)
    }
    fn parent<'a>(&self, path: &'a str) -> Result<(File, &'a str)> {
        require(allowed(path), "PATH")?;
        let (dir, name) = path.rsplit_once('/').ok_or("PATH")?;
        Ok((enter(&self.fd, dir)?, name))
    }
    pub fn read(&self, path: &str) -> Result<Value> {
        let (dir, name) = self.parent(path)?;
        let text = file_at(&dir, name)?;
        Ok(json!({"path":path,"sha256":hash(&text),"content":text}))
    }
    pub fn edit(&self, path: &str, edit: Edit, apply: bool) -> Result<Value> {
        self.revalidate()?;
        let (dir, name) = self.parent(path)?;
        validate(&edit.content)?;
        check_json(path, &edit.content)?;
        let compare = || match file_at(&dir, name) {
            Ok(text) => require(edit.expected == hash(&text), "STALE"),
            Err("MISSING") if edit.expected.is_null() => Ok(()),
            Err(code) => Err(code),
        };
        compare()?;
        if apply {
            let tmp = format!(".maoe-{}.tmp", std::process::id());
            let mut out = File::from(
                openat(
                    &dir,
                    tmp.as_str(),
                    OFlags::WRONLY
                        | OFlags::CREATE
                        | OFlags::EXCL
                        | OFlags::CLOEXEC
                        | OFlags::NOFOLLOW,
                    Mode::RUSR | Mode::WUSR,
                )
                .map_err(|_| "CREATE")?,
            );
            let result = (|| {
                out.write_all(edit.content.as_bytes())
                    .and_then(|_| out.sync_all())
                    .map_err(|_| "WRITE")?;
                compare()?;
                renameat(&dir, tmp.as_str(), &dir, name).map_err(|_| "RENAME")
            })();
            if result.is_err() {
                let _ = unlinkat(&dir, tmp.as_str(), AtFlags::empty());
            }
            result?;
        }
        Ok(json!({"path":path,"sha256":hash(&edit.content),"applied":apply}))
    }
}
