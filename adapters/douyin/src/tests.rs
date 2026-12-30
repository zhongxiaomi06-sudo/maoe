use crate::structure::{collect, FILES, ID, TASK};
use serde_json::json;
use std::{
    fs::{self, File},
    io,
    os::unix::fs::{symlink, MetadataExt},
    path::{Path, PathBuf},
};
use tempfile::TempDir;

const VERSION: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
fn write(path: &Path, text: &str) -> io::Result<()> {
    fs::create_dir_all(path.parent().ok_or(io::ErrorKind::InvalidInput)?)?;
    fs::write(path, text)
}
fn fixture() -> io::Result<(TempDir, PathBuf, PathBuf)> {
    let temp = tempfile::tempdir()?;
    let home = temp.path().canonicalize()?;
    let root = home.join("兴趣卡");
    let card = root.join("forest-pantry");
    fs::create_dir_all(&card)?;
    let m = card.metadata()?;
    write(
        &home
            .join(".maoe-independent/intake/projects")
            .join(ID)
            .join("project.json"),
        &json!({"id":ID,"version":VERSION,"parked":false,"root":card,
            "identity":format!("{}-{}", m.dev(), m.ino())})
        .to_string(),
    )?;
    write(
        &root.join("作品/目录.json"),
        &json!({"platform":"douyin","pathBase":"repository-root","projects":[
            {"projectId":ID,"original":"forest-pantry","entry":"作品/01-储藏室/README.md",
             "design":"forest-pantry/DESIGN.md","window":{"number":"01","workRoot":"forest-pantry"}}
        ]})
        .to_string(),
    )?;
    write(&root.join(TASK), &format!("{ID} forest-pantry/"))?;
    write(
        &card.join(".dycard/project.json"),
        &json!({"projectId":ID,"version":1,"platform":"ext","remoteRoot":"card-app"}).to_string(),
    )?;
    for name in FILES {
        let content = if name.ends_with("assets-manifest.json") {
            "[{}]"
        } else {
            r#"{"ok":true}"#
        };
        write(&card.join(name), content)?;
    }
    Ok((temp, home, card))
}

#[test]
fn only_the_offline_allowlist_can_be_read() -> io::Result<()> {
    let (_tmp, home, card) = fixture()?;
    write(&card.join("src/other.ts"), "unselected marker")?;
    let data = collect(&home, ID, VERSION).map_err(io::Error::other)?;
    assert_eq!(
        data["files"].as_array().map(Vec::len),
        Some(FILES.len() + 1)
    );
    assert!(!data.to_string().contains("unselected marker"));
    assert_eq!(collect(&home, "card_1_ext", VERSION), Err("INPUT"));
    assert_eq!(collect(&home, ID, &"a".repeat(64)), Err("STALE"));
    write(&card.join(".dycard/project.json"), "{}")?;
    assert_eq!(collect(&home, ID, VERSION), Err("BINDING"));
    Ok(())
}

#[test]
fn missing_bad_or_cross_project_inputs_fail_closed() -> io::Result<()> {
    let (_tmp, home, card) = fixture()?;
    let base = home.join("兴趣卡");
    write(&card.join("feed/feed-card.json"), "[]")?;
    assert_eq!(collect(&home, ID, VERSION), Err("JSON"));
    fs::remove_file(card.join("DESIGN.md"))?;
    assert_eq!(collect(&home, ID, VERSION), Err("MISSING"));
    write(&base.join("作品/目录.json"), r#"{"projects":[]}"#)?;
    assert_eq!(collect(&home, ID, VERSION), Err("CATALOG"));
    Ok(())
}

#[test]
fn no_link_escape_and_no_large_or_sensitive_payload() -> io::Result<()> {
    let (_tmp, home, card) = fixture()?;
    let path = card.join("DESIGN.md");
    let decoy = home.join("elsewhere.md");
    fs::rename(&path, &decoy)?;
    symlink(&decoy, &path)?;
    assert!(collect(&home, ID, VERSION).is_err());
    fs::remove_file(&path)?;
    fs::hard_link(&decoy, &path)?;
    assert_eq!(collect(&home, ID, VERSION), Err("FILE_KIND_OR_SIZE"));
    fs::remove_file(&path)?;
    File::create(&path)?.set_len(262145)?;
    assert_eq!(collect(&home, ID, VERSION), Err("FILE_KIND_OR_SIZE"));
    write(&path, "-----BEGIN PRIVATE KEY")?;
    assert_eq!(collect(&home, ID, VERSION), Err("SENSITIVE"));
    write(&path, "book")?;
    let original = card.join(".tmp");
    fs::rename(&original, home.join("tmp"))?;
    symlink(home.join("tmp"), &original)?;
    assert_eq!(collect(&home, ID, VERSION), Err("DIRECTORY"));
    Ok(())
}
