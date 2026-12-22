"""macOS picker for verified local launchers. Project names are data, never AppleScript."""

import os
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab  # noqa: E402

PICK = """
on run rows
    set question to "选择要打开的项目，可按住 ⌘ 多选。各项目独立运行。"
    set answer to choose from list rows with title "MAOE" with prompt question ¬
        with multiple selections allowed
    if answer is false then return ""
    set indexes to ""
    repeat with i from 1 to count rows
        if answer contains item i of rows then set indexes to indexes & i & " "
    end repeat
    return indexes
end run
"""


def entry(key):
    if key == "maoe":
        return lab.ROOT / "启动 MAOE.command"
    script = lab.binding(key)[0] / "启动.command"
    info = script.lstat()
    lab.check(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.getuid()
        and info.st_nlink == 1
        and info.st_mode & 0o777 == 0o700
        and info.st_size <= 4096
        and script.read_text(encoding="utf8") == lab.launcher(key),
        "启动文件已变化，请核对主控",
    )
    return script


def choices():
    result = []
    blocked = 0
    for folder in lab.private(lab.REGISTRY).iterdir():
        key = folder.name
        if not lab.ID.fullmatch(key):
            continue
        try:
            info = lab.profile(key, allow_main=True)
            if not lab.linked(key):
                continue
            entry(key)
            title = "MAOE 主窗口" if key == "maoe" else str(info["name"])
            result.append((key, " ".join(title.split())[:64]))
        except (KeyError, OSError, ValueError):
            blocked += 1
    result.sort(key=lambda item: (item[0] != "maoe", item[1], item[0]))
    return result, blocked


def main():
    rows, blocked = choices()
    if sys.argv[1:] == ["--check"]:
        print(f"可选 {len(rows)} 个窗口，异常 {blocked} 个。未启动窗口。")
        return int(bool(blocked))
    lab.check(not sys.argv[1:] and rows, "无可选窗口或参数错误，请核对项目关联。")
    if blocked:
        print(f"{blocked} 个入口绑定异常，已跳过。")
    labels = [f"{n:02d}  {name}" for n, (_, name) in enumerate(rows, 1)]
    result = subprocess.run(
        ["/usr/bin/osascript", "-e", PICK, *labels], capture_output=True, check=True, text=True
    )
    for token in result.stdout.split():
        lab.check(token.isdecimal() and 1 <= int(token) <= len(rows), "选择已失效")
        key = rows[int(token) - 1][0]
        lab.check(lab.linked(key), "项目关联已撤销")
        subprocess.run(["/usr/bin/open", str(entry(key))], check=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError):
        sys.exit("请核对项目关联与启动文件，或在主窗口查看启动命令。")
