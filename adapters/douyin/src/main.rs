#![forbid(unsafe_code)]
mod card;
mod platform;
mod structure;

use card::{Card, Edit};
use platform::Platform;
use serde_json::{json, Value};
use std::{env, io::Read, path::PathBuf, process::ExitCode};

type Result<T> = std::result::Result<T, &'static str>;
fn require(ok: bool, code: &'static str) -> Result<()> {
    if ok {
        Ok(())
    } else {
        Err(code)
    }
}

fn run(args: &[String]) -> Result<Value> {
    let home = PathBuf::from(env::var_os("HOME").ok_or("HOME")?);
    // This branch never constructs the online platform or grants a Card handle.
    if args.first().is_some_and(|a| a == "story-input") {
        return structure::send(&home, args);
    }
    let root = env::var_os("MAOE_DOUYIN_ROOT")
        .map(PathBuf::from)
        .unwrap_or_else(|| home.join("兴趣卡/.maoe-lab/cards"));
    let cli = env::var_os("MAOE_DOUYIN_CLI")
        .map(PathBuf::from)
        .ok_or("CLI_PATH")?;
    dispatch(
        &Platform::new(root, cli)?,
        args,
        &mut std::io::stdin().lock(),
    )
}
fn valid_id(s: &str) -> bool {
    s.strip_prefix("card_")
        .and_then(|s| s.strip_suffix("_ext"))
        .is_some_and(|digits| {
            (1..=24).contains(&digits.len()) && digits.bytes().all(|b| b.is_ascii_digit())
        })
}
fn dispatch(platform: &Platform, args: &[String], input: &mut impl Read) -> Result<Value> {
    let a = args.iter().map(String::as_str).collect::<Vec<_>>();
    let id = match a.as_slice() {
        ["inventory"] => {
            let mut rows = platform.list()?;
            for row in &mut rows {
                row.bound = Card::binding(&platform.root, &row.id).is_ok();
            }
            return Ok(json!({"total":rows.len(),"projects":rows}));
        }
        ["status" | "verify" | "files" | "check", id]
        | ["check", id, "--sources"]
        | ["read" | "write", id, _]
        | ["write", id, _, "--apply"] => *id,
        _ => return Err("ARGUMENTS"),
    };
    require(valid_id(id), "ID")?;
    let card = Card::locked(&platform.root, id)?;
    require(
        platform.list()?.iter().any(|p| p.id == id),
        "NOT_ON_PLATFORM",
    )?;
    match a.as_slice() {
        ["status", _] => Ok(json!({"clean":platform.clean(&card)?})),
        ["verify", _] => platform.verify(&card),
        ["files", _] => Ok(json!({"files":card.files()?})),
        ["read", _, path] => card.read(path),
        ["check", _, ..] => card.check(a.len() == 3),
        ["write", _, path, ..] => {
            let mut raw = Vec::new();
            input
                .take(2_000_001)
                .read_to_end(&mut raw)
                .map_err(|_| "INPUT")?;
            require(raw.len() <= 2_000_000, "INPUT")?;
            let edit: Edit = serde_json::from_slice(&raw).map_err(|_| "EDIT")?;
            card.edit(path, edit, a.len() == 4)
        }
        _ => Err("ARGUMENTS"),
    }
}
fn main() -> ExitCode {
    match run(&env::args().skip(1).collect::<Vec<_>>()) {
        Ok(data) => {
            println!("{}", json!({"ok":true,"data":data}));
            ExitCode::SUCCESS
        }
        Err(code) => {
            println!(
                "{}",
                json!({"ok":false,"error":{"code":code,"message":code}})
            );
            ExitCode::FAILURE
        }
    }
}
#[cfg(test)]
mod tests;
