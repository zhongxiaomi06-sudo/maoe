"""Offline DSH project and maintenance views with synthetic project responses.

Do not let any mutating request reach a provider. The native /maoe projects
command and the command-view renderer still run in a disposable DSH profile.
"""

import traceback
from urllib.parse import urlsplit

from native_smoke import host
from playwright.sync_api import expect, sync_playwright

RID = "00000000-0000-4000-8000-000000000009"
OLDER = "00000000-0000-4000-8000-000000000019"
HASH = "9" * 64
HEAD = "1" * 40
GOAL = "合成样本第一行\n保留最后一行"
FEEDBACK = "点右侧按钮没有反应\n<img src=x onerror=alert(1)>"
PEOPLE = ("deepseek", "kimi", "codex")
EVIDENCE = "not ok 1 - 两个分支的日程必须相同\n<img src=x onerror=alert(1)>"
RETURN_NOTE = "只修复原实现，保留两条分支。"
CONDITION = "切换动机时，日程必须保持不变。"
AMENDED_HASH = "a" * 64
MAINT = "00000000-0000-4000-8000-000000000029"
FILES = ["core.js", "src/data.mjs", "lib/view.cjs"]
FAULTS = ["空值必须返回空数组", "日期跨月后保留原顺序"]


def ballot(phase, agreed=True):
    return [
        {
            "phase": phase,
            "hash": HASH if phase == "vote" else "",
            "id": agent,
            "text": "合成依据 " + agent + " <img src=x onerror=alert(1)>",
            "state": "returned",
            "input": 12,
            "output": 8,
            "agree": agreed or agent != "kimi",
            "model": "fixture-model",
            "responseModel": "fixture-receipt",
            "reason": "合成表决理由" if phase == "vote" else "",
            "tools": [
                {"name": "read", "file": "sample.md", "ok": True, "sha": HASH, "start": 2},
                {
                    "name": "research",
                    "ok": True,
                    "notices": ["合成通告"],
                    "sources": [
                        {"title": "合成来源", "url": "javascript:alert(1)", "excerpt": "合成摘要"}
                    ],
                },
                {"name": "test_project", "ok": True, "output": "测试文本"},
            ],
        }
        for agent in PEOPLE
    ]


def smoke(web, address):
    origin = "http://" + urlsplit(address).netloc
    browser = web.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(locale="zh-CN", viewport={"width": 1340, "height": 910})
    page.set_default_timeout(13500)
    errors, writes = [], []
    projects = [
        {"id": k, "name": "合成项目 " + k, "head": HEAD, "files": 5} for k in ("Alpha", "Beta")
    ]
    prior = {
        "id": OLDER,
        "title": "另一个项目",
        "project": "Beta",
        "status": "stopped",
        "updated": 1,
        "revision": 1,
        "head": HEAD,
        "goal": "旧记录",
        "rounds": [{"goal": "旧记录", "rows": ballot("study")}],
    }
    run = {
        "id": RID,
        "title": "本轮任务",
        "project": "Alpha",
        "status": "studying",
        "updated": 2,
        "revision": 1,
        "head": HEAD,
        "goal": GOAL,
        "rounds": [{"goal": GOAL, "rows": ballot("study")}],
        "plan": {
            "goal": "调整合成文件",
            "files": ["sample.md", "card.js", "card.css"],
            "owners": {"sample.md": "codex", "card.js": "kimi", "card.css": "kimi"},
            "acceptance": ["保留标题"],
            "test": "fixture-only",
            "hash": HASH,
        },
    }
    started = False
    picker, picks = False, []
    maintenance = {}
    project_requests = []
    available = set(PEOPLE)

    def reply(data):
        nonlocal started
        action = data["action"]
        if action == "list":
            return {
                "picker": picker,
                "projects": projects,
                "runs": (
                    ([maintenance] if maintenance else [])
                    + ([run] if started else []) + [prior]
                ),
                "profiles": [
                    {"id": k, "model": "synthetic", "ready": k in available} for k in PEOPLE
                ],
            }
        if action == "get":
            return {OLDER: prior, RID: run, MAINT: maintenance}[data["id"]]
        if action == "pick":
            assert data == {"action": "pick"}
            picks.append(data)
            if len(picks) == 1:
                return {"project": None}
            if len(picks) == 2:
                return {"error": "MISSING"}
            projects.append({"id": "Gamma", "name": "本机合成项目", "head": HEAD, "files": 7})
            return {"project": "Gamma"}
        writes.append(data)
        if action == "start":
            assert data == {"action": "start", "project": "Alpha", "head": HEAD, "text": GOAL}
            started = True
            return {"id": RID}
        if action == "maintain":
            assert data == {
                "action": "maintain", "project": "Beta", "head": HEAD,
                "files": FILES, "goals": FAULTS, "confirm": True,
            }
            maintenance.update(
                id=MAINT, title="离线维护样本", project="Beta", head=HEAD, status="editing",
                mode="maintenance", files=FILES, goals=FAULTS, updated=3,
                folder="fixture/isolated", changes=[], checks=[],
                rounds=[{"goal": "合成修复", "rows": [
                    {"id": "kimi", "phase": "test", "ticket": 1, "state": "waiting"},
                ]}],
            )
            return {"id": MAINT}
        if action == "stop" and data["id"] == MAINT:
            assert data == {"action": "stop", "id": MAINT}
            maintenance.update(status="stopped")
            return {"id": MAINT}
        assert data["id"] == RID
        if action == "stop":
            run.update(status="stopped", revision=2)
        elif action == "retry" and run.get("repair"):
            assert data == {"action": "retry", "id": RID, "revision": 7}
            run.update(status="complete", revision=8, test={"ok": True, "output": "合成复验输出"})
            run["rounds"][-1]["rows"].append({
                "id": "kimi", "phase": "edit", "state": "returned",
                "feedback": FEEDBACK, "text": "合成修复结果",
            })
        elif action == "retry":
            assert data["revision"] == 2
            run.update(status="disputed", revision=3)
            run["rounds"][0]["rows"].append(
                {"id": "kimi", "phase": "vote", "state": "failed", "code": "NO_VOTE"}
            )
            run["rounds"][0]["rows"].extend(ballot("vote", False))
        elif action == "continue":
            assert data["revision"] == 3 and data["text"] == "保留标题"
            run.update(status="ready", revision=4)
            run["rounds"].append({"goal": data["text"], "rows": ballot("study") + ballot("vote")})
            run["rounds"][-1]["rows"][-1]["hash"] = "0" * 64
        elif action == "amend":
            assert data == {
                "action": "amend", "id": RID, "revision": 14, "hash": HASH, "text": CONDITION,
            }
            run.update(status="ready", revision=15, canAmend=False)
            run["plan"]["acceptance"].append(CONDITION)
            run["plan"]["hash"] = AMENDED_HASH
            votes = ballot("vote")
            for vote in votes:
                vote["hash"] = AMENDED_HASH
            run["rounds"].append({"goal": GOAL, "rows": votes, "studyRound": 3})
        elif action == "approve":
            assert data == {"action": "approve", "id": RID, "hash": HASH, "revision": 4}
            run.update(status="editing", revision=5, approved={"hash": HASH, "revision": 4})
        elif action == "repair" and run.get("failureRepair"):
            assert data == {
                "action": "repair", "id": RID, "revision": 10, "hash": HASH,
                "text": RETURN_NOTE, "owner": "codex",
            }
            run.update(
                status="complete", revision=11, code=None, failureRepair=None,
                failureRepairLocked=False, test={"ok": True, "output": "原测试复验通过"},
            )
            end = run["rounds"][-1]
            end.update(status=run["status"], test=run["test"])
            end["rows"].append({
                "id": "codex", "phase": "edit", "state": "returned",
                "feedback": RETURN_NOTE, "text": "实现已修改",
                "failureEvidence": EVIDENCE + "\nindex.html:17", "failureAttempt": 1,
            })
        elif action == "repair":
            assert data == {
                "action": "repair", "id": RID, "revision": 6, "hash": HASH,
                "text": FEEDBACK, "owner": "kimi",
            }
            run.update(
                status="interrupted", revision=7, test=None,
                repair={"id": "fixture", "text": FEEDBACK, "owner": "kimi"},
            )
            run["rounds"][-1]["rows"].append({
                "id": "kimi", "phase": "edit", "state": "failed",
                "feedback": FEEDBACK, "code": "UNCERTAIN",
            })
        else:
            raise AssertionError(action)
        return {"id": RID}

    def route(req):
        request = req.request
        if not request.url.startswith(origin + "/"):
            return req.abort()
        if request.url == origin + "/maoe/api/projects":
            try:
                assert request.method == "POST"
                assert request.headers.get("x-maoe-request") == "projects"
                project_requests.append(request.post_data_json["action"])
                data = reply(request.post_data_json)
                return req.fulfill(status=400 if "error" in data else 200, json=data)
            except Exception as exc:
                errors.append(type(exc).__name__)
                return req.fulfill(status=400, json={"error": "INPUT"})
        if request.method != "GET" and request.url.startswith(origin + "/maoe/"):
            errors.append("unexpected request")
            return req.abort()
        return req.continue_()

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    page.route("**/*", route)
    page.on("download", lambda _: errors.append("unexpected download"))
    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
    page.goto(address, wait_until="domcontentloaded")
    click("继续")
    expect(page.locator("body")).to_contain_text("MAOE Probe")
    editor = page.locator("[data-composer-input][contenteditable=true]").first
    editor.click()
    page.keyboard.insert_text("保留原生草稿")
    click("协作")
    expect(page.get_by_role("link", name="独立配音")).to_have_attribute(
        "href", "/maoe/speech.html"
    )
    click("项目协作")
    cards = page.get_by_label("MAOE 项目协作", exact=True)
    expect(cards).to_have_count(1)
    card = cards.first
    expect(card).to_contain_text("选择已授权项目")
    expect(editor).to_have_text("保留原生草稿")
    assert not card.get_by_role("button", name="从 Mac 选择项目").count()
    picker = True
    click("刷新项目")
    chooser = card.get_by_label("选择已授权项目")
    chooser.select_option("Beta")
    click("从 Mac 选择项目")
    expect(chooser).to_be_enabled()
    expect(chooser).to_have_value("Beta")
    click("从 Mac 选择项目")
    expect(card).to_contain_text("不是受支持的 Git 仓库")
    expect(chooser).to_have_value("Beta")
    click("从 Mac 选择项目")
    expect(chooser).to_have_value("Gamma")
    assert len(picks) == 3 and not writes
    print("Synthetic Mac picker: availability, cancel, refresh and opaque selection passed.")
    card.get_by_label("选择已授权项目").select_option("Alpha")
    card.get_by_label("项目需求").fill(GOAL)
    click("核对调查范围")
    expect(card).to_contain_text(HEAD)
    expect(card).to_contain_text("3 次调查和 3 次表决")
    click("取消确认")
    assert not writes
    click("核对调查范围")
    click("确认开始调查")
    expect(card).to_contain_text("三方查证中")
    click("停止后续任务")
    click("从中断处恢复")
    assert len(writes) == 2
    click("确认恢复")
    expect(card).to_contain_text("尚未达成共识")
    expect(card).to_contain_text("Kimi 有异议")
    assert not card.locator('[role="alert"]:visible').count()
    card.get_by_text("本轮证据与三方发言", exact=False).first.click()
    expect(card.get_by_text("历史尝试", exact=False).first).to_be_visible()
    card.get_by_text("本轮证据与三方发言", exact=False).first.click()
    expect(card.get_by_text("合成表决理由", exact=True).first).to_be_visible()
    assert card.locator("img,script,iframe").count() == 0
    assert not page.get_by_role("button", name="批准方案").count()
    assert not card.get_by_role("button", name="补充验收", exact=True).count()
    print("Native menu, existing draft, paid-action gates and disagreement passed.", flush=True)

    card.get_by_label("下一轮要求").fill("保留标题")
    click("核对下一轮")
    click("确认继续调查")
    expect(card).to_contain_text("等你批准")
    expect(card).to_contain_text("同意 2 / 3")
    assert not page.get_by_role("button", name="批准方案").count()
    run["rounds"][-1]["rows"][-1]["hash"] = HASH
    click("刷新项目")
    expect(card).to_contain_text("同意 3 / 3")
    card.get_by_text("本轮证据与三方发言", exact=False).first.click()
    card.get_by_text("Codex · 查证", exact=False).first.click()
    card.locator("summary:visible").filter(has_text="查阅工具回执").click()
    expect(
        card.get_by_text("成功 · read · sample.md · 第 2 行起", exact=True).nth(2)
    ).to_be_visible()
    card.locator("summary:visible").filter(has_text="合成来源").click()
    assert card.locator('a[href^="javascript"]').count() == 0
    expect(card.get_by_text("合成摘要", exact=True).nth(2)).to_be_visible()
    card.locator("summary:visible").filter(has_text="工具检查输出").click()
    expect(card.get_by_text("测试文本", exact=True).nth(2)).to_be_visible()
    expect(card.locator("code").filter(has_text="sample.md").locator("..")).to_contain_text("Codex")
    click("批准方案")
    assert len(writes) == 4
    expect(card).to_contain_text("已核对方案　" + HASH)
    expect(card).to_contain_text("本机副本")
    click("确认在副本中执行")
    expect(card).to_contain_text("副本执行中")
    expect(card.get_by_label("失败现象")).to_have_count(0)
    run.update(
        status="complete",
        revision=6,
        approved={"hash": "0" * 64, "revision": 4},
        folder="fixture/output",
        changes=[{"file": "sample.md", "added": 2, "removed": 1}],
        test={"ok": True, "output": "合成检查输出"},
    )
    run["rounds"][1]["rows"].extend(ballot("edit"))
    expect(card).to_contain_text("副本自动检查通过。界面和实际操作仍需验证", timeout=8000)
    expect(card).to_contain_text("fixture/output")
    expect(card).to_contain_text("1 行 → 2 行")
    print("Synthetic approval binding, tool receipts, polling and test status passed.", flush=True)
    # Stale approval cannot enable a repair. An ordinary new request remains possible.
    expect(card.get_by_label("失败现象")).to_have_count(0)
    expect(card.get_by_label("下一轮要求")).to_be_visible()
    run["approved"]["hash"] = HASH
    click("刷新项目")
    feedback = card.get_by_label("失败现象")
    owner = card.get_by_label("选择原负责人")
    measure = card.get_by_role("button", name="核对纠错范围")
    expect(feedback).to_be_visible()
    expect(owner.locator("option")).to_have_count(3)
    expect(owner.locator("option[value=deepseek]")).to_have_count(0)
    feedback.fill(FEEDBACK)
    expect(measure).to_be_disabled()
    owner.select_option("codex")
    expect(card).to_contain_text("可修改的副本文件　sample.md")
    owner.select_option("kimi")
    expect(card).to_contain_text("可修改的副本文件　card.js、card.css")
    click("补充新要求")
    request = card.get_by_label("下一轮要求")
    expect(request).to_have_value("")
    request.fill("这是新的范围")
    click("核对下一轮")
    expect(card).to_contain_text("3 次调查和 3 次表决")
    click("取消确认")
    click("按原方案纠错")
    expect(feedback).to_have_value(FEEDBACK)
    expect(owner).to_have_value("kimi")
    measure.click()
    scope = card.get_by_label("纠错文件范围")
    expect(scope).to_contain_text("Kimi 仅可修改")
    expect(scope.locator("code")).to_have_text(["card.js", "card.css"])
    expect(scope).to_contain_text("fixture-only")
    expect(card).to_contain_text("最多 1 次纠错任务")
    expect(card).to_contain_text("模型调用可能计费")
    expect(card).not_to_contain_text("将向三方发送")
    click("取消确认")
    assert len(writes) == 5
    measure.click()
    click("确认纠错并复验")
    expect(card).to_contain_text("本轮中断")
    expect(feedback).to_have_count(0)
    click("从中断处恢复")
    expect(scope.locator("code")).to_have_text(["card.js", "card.css"])
    expect(card).to_contain_text("最多 1 次纠错任务")
    expect(card).to_contain_text("上一次未完成的请求也可能计费")
    click("确认恢复")
    expect(card).to_contain_text("合成复验输出")
    expect(feedback).to_have_value("")
    click("补充新要求")
    expect(request).to_have_value("这是新的范围")
    repair = card.locator("summary").filter(has_text="Kimi · 纠错 · 已返回")
    if not repair.is_visible():
        card.get_by_text("本轮证据与三方发言", exact=False).first.click()
    repair.click()
    expect(card.get_by_text("反馈的失败现象", exact=True).last).to_be_visible()
    expect(card.get_by_text("点右侧按钮没有反应", exact=False).last).to_be_visible()
    assert card.locator("img,script,iframe").count() == 0
    print("Bound single-owner repair, separate drafts, billing review and feedback history passed.")
    click("全部项目")
    card.get_by_label("筛选任务所属项目").select_option("Beta")
    expect(card).not_to_contain_text("本轮任务")
    card.get_by_text("另一个项目", exact=True).click()
    expect(card).to_contain_text("旧记录")
    expect(editor).to_have_text("保留原生草稿")
    assert [x["action"] for x in writes] == [
        "start", "stop", "retry", "continue", "approve", "repair", "retry"
    ]

    page.evaluate("id=>{location.hash='maoe-project-'+id}", RID)
    expect(cards).to_have_count(2)
    expect(cards.last).to_contain_text("检查通过")
    page.set_viewport_size({"width": 375, "height": 780})
    # The host sidebar closes with an animation on resize.
    page.wait_for_function("""()=>{
        const el=Array.from(document.querySelectorAll('[aria-label="MAOE 项目协作"]')).at(-1)
        return el && el.clientWidth>235 && el.scrollWidth<=el.clientWidth+1
    }""")
    click("关闭记录")
    expect(cards).to_have_count(1)
    expect(editor).to_have_text("保留原生草稿")
    editor.click()
    page.keyboard.press("End")
    for _ in "保留原生草稿":
        page.keyboard.press("Backspace")
    expect(editor).to_have_text("")
    # After clearing the editor DSH may replace the focused contenteditable.
    editor.click()
    expect(editor).to_be_focused()
    editor.press_sequentially("/maoe project " + RID, delay=25)
    expect(editor).to_have_text("/maoe project " + RID)
    page.keyboard.press("Enter")
    expect(cards.filter(has_text="检查通过")).to_have_count(1)
    assert len(writes) == 7 and not errors
    print("Cross-project selection and 375px deep-link preview passed. No live provider requests.")
    # Simulate a new approved plan where Kimi finished writing a test that failed.
    panel = cards.filter(has_text="本轮任务").last
    run["plan"].update(
        files=["branch.js", "index.html", "branch.test.mjs"],
        owners={"branch.js": "codex", "index.html": "deepseek", "branch.test.mjs": "kimi"},
    )
    run.update(
        revision=9, status="failed", code="TEST_FAILED", test=None, repair=None,
        failureRepair={"owners": ["codex", "deepseek"], "remaining": 2, "evidence": EVIDENCE},
        failureRepairLocked=True,
    )
    run["rounds"][-1]["rows"].append({
        "id": "kimi", "phase": "edit", "state": "failed", "code": "TEST_FAILED",
        "tools": [{"name": "test_project", "ok": False, "output": EVIDENCE}],
    })
    refresh = panel.get_by_role("button", name="刷新项目")
    refresh.click()
    expect(panel.get_by_label("失败证据")).to_contain_text(EVIDENCE)
    expect(panel).to_contain_text("还可退回 2 次")
    expect(panel.get_by_role("button", name="从中断处恢复")).to_have_count(0)
    authors = panel.get_by_label("选择原负责人")
    expect(authors.locator("option[value=kimi]")).to_have_count(0)
    expect(authors.locator("option")).to_have_count(3)
    check = panel.get_by_role("button", name="核对纠错范围")
    expect(check).to_be_disabled()
    # An ineligible suggestion is ignored, and selecting a valid one never spends a call.
    run["failureRepair"]["suggestedOwner"] = "kimi"
    refresh.click()
    expect(authors).to_be_enabled()
    expect(authors).to_have_value("")
    expect(check).to_be_disabled()
    run["revision"] = 10
    run["failureRepair"].update(suggestedOwner="deepseek", evidence=EVIDENCE + "\nindex.html:17")
    refresh.click()
    expect(authors).to_have_value("deepseek")
    expect(panel).to_contain_text("建议退回 DeepSeek")
    expect(panel).to_contain_text("可修改的副本文件　index.html")
    authors.select_option("")
    expect(check).to_be_disabled()
    authors.select_option("codex")
    panel.get_by_label("失败现象").fill(RETURN_NOTE)
    check.click()
    expect(panel.get_by_label("纠错文件范围").locator("code")).to_have_text(["branch.js"])
    expect(panel).to_contain_text("原测试文件保持不变")
    expect(panel).to_contain_text("只向 Codex 派发最多 1 次纠错任务")
    expect(panel).to_contain_text("模型调用可能计费")
    assert not panel.locator("img,script,iframe").count()
    panel.get_by_role("button", name="取消确认").click()
    assert len(writes) == 7
    check.click()
    panel.get_by_role("button", name="确认纠错并复验").click()
    expect(panel).to_contain_text("原测试复验通过")
    expect(panel.get_by_label("失败证据")).to_have_count(0)
    assert not panel.locator('[role="alert"]:visible').count()
    fixed = panel.locator("summary").filter(has_text="Codex · 纠错 · 已返回")
    if not fixed.is_visible():
        panel.get_by_text("本轮证据与三方发言", exact=False).first.click()
    fixed.click()
    panel.get_by_text("退回时的测试证据 · 第 1 次", exact=True).click()
    expect(fixed.locator("..")).to_contain_text(EVIDENCE)
    assert not panel.locator("img,script,iframe").count()
    run.update(
        revision=12, status="interrupted", test=None, code="UNCERTAIN",
        failureRepairLocked=True, failureRepairExhausted=False,
    )
    refresh.click()
    expect(panel).to_contain_text("原测试已锁定")
    expect(panel.get_by_role("button", name="从中断处恢复")).to_have_count(0)
    run.update(
        revision=13, status="failed", test=None, code="TEST_FAILED",
        failureRepairLocked=True, failureRepairExhausted=True,
    )
    refresh.click()
    expect(panel).to_contain_text("退回次数已用完")
    expect(panel.get_by_role("button", name="从中断处恢复")).to_have_count(0)
    expect(authors).to_have_count(0)
    expect(panel.get_by_label("下一轮要求")).to_be_visible()
    assert len(writes) == 8 and not errors
    print("Synthetic failed-test handoff, retained checks and exhausted budget passed.")
    # Keep full re-investigation independent of acceptance-only amendments.
    run.update(
        revision=14, status="disputed", code=None, approved=None, canAmend=True,
        failureRepairLocked=False, failureRepairExhausted=False,
    )
    run["rounds"].append({"goal": GOAL, "rows": ballot("study") + ballot("vote", False)})
    refresh.click()
    add = panel.get_by_role("button", name="补充验收", exact=True)
    expect(add).to_be_visible()
    next_goal = panel.get_by_label("下一轮要求")
    next_goal.fill("需要先调查新的目标")
    add.click()
    condition = panel.get_by_label("新增验收要求")
    expect(condition).to_have_value("")
    confirm_change = panel.get_by_role("button", name="核对补充验收")
    expect(confirm_change).to_be_disabled()
    condition.fill("字" * 651)
    expect(confirm_change).to_be_disabled()
    condition.fill(" 保留标题 ")
    expect(confirm_change).to_be_disabled()
    expect(panel).to_contain_text("原方案已有这条验收要求")
    condition.fill(CONDITION)
    panel.get_by_role("button", name="补充新要求").click()
    expect(next_goal).to_have_value("需要先调查新的目标")
    panel.get_by_role("button", name="核对下一轮").click()
    expect(panel).to_contain_text("3 次调查和 3 次表决")
    panel.get_by_role("button", name="取消确认").click()
    add.click()
    expect(condition).to_have_value(CONDITION)
    confirm_change.click()
    expect(panel).to_contain_text("沿用第 3 轮调查")
    expect(panel).to_contain_text("最多 3 次表决")
    expect(panel).to_contain_text("模型调用可能计费")
    expect(panel).to_contain_text("原方案标识　" + HASH)
    expect(panel).not_to_contain_text("3 次调查和 3 次表决")
    panel.get_by_role("button", name="取消确认").click()
    assert len(writes) == 8
    confirm_change.click()
    panel.get_by_role("button", name="确认补充并重新表决").click()
    expect(panel).to_contain_text("等你批准")
    expect(panel).to_contain_text("沿用第 3 轮调查")
    expect(panel).to_contain_text(CONDITION)
    expect(add).to_have_count(0)
    panel.get_by_role("button", name="批准方案").click()
    expect(panel).to_contain_text("已核对方案　" + AMENDED_HASH)
    assert len(writes) == 9 and not errors
    print("Synthetic acceptance-only amendment, fresh voting and separate approval passed.")
    panel.get_by_role("button", name="取消确认").click()
    panel.get_by_role("button", name="全部项目").click()
    panel = cards.last
    selector = panel.get_by_label("选择已授权项目")
    selector.select_option("Beta")
    expect(panel.locator("button[aria-pressed]")).to_have_count(2)
    expect(panel.get_by_role("button", name="三方讨论", exact=True)).to_be_visible()
    expect(panel.get_by_role("button", name="云端修复", exact=True)).to_be_visible()
    panel.get_by_label("项目需求").fill("普通讨论草稿")
    panel.get_by_role("button", name="云端修复", exact=True).click()
    paths = panel.get_by_label("已提交 JS 路径")
    first, second = [panel.get_by_label(f"故障 {n}", exact=True) for n in [1, 2]]
    check = panel.get_by_role("button", name="核对修复范围")
    expect(check).to_be_disabled()
    first.fill(FAULTS[0])
    second.fill(FAULTS[1])
    for invalid in ["../a.js", "/tmp/a.js", "a.js\na.js", "a.ts", "a.test.js", "a.spec.mjs",
                    "tests/stub.js", "src/test-code.js", "foo/__tests__/x.cjs",
                    "\n".join(f"{n}.js" for n in range(5))]:
        paths.fill(invalid)
        expect(check).to_be_disabled()
    paths.fill("  " + "\n\n".join(FILES) + "\n")
    second.fill(" " + FAULTS[0])
    expect(check).to_be_disabled()
    second.fill("字" * 1501)
    expect(check).to_be_disabled()
    second.fill("  " + FAULTS[1] + " ")
    panel.get_by_role("button", name="三方讨论", exact=True).click()
    expect(panel.get_by_label("项目需求")).to_have_value("普通讨论草稿")
    panel.get_by_role("button", name="云端修复", exact=True).click()
    expect(first).to_have_value(FAULTS[0])
    check.click()
    expect(selector).to_be_disabled()
    expect(panel).to_contain_text(HEAD)
    expect(panel).to_contain_text("最多 5 次云端任务派发")
    expect(panel).to_contain_text("模型调用可能计费")
    expect(panel).to_contain_text("不会覆盖原仓库或发布")
    expect(panel).to_contain_text("完整源码将交给云端模型")
    for value in FILES + FAULTS:
        expect(panel).to_contain_text(value)
    panel.get_by_role("button", name="取消确认").click()
    assert len(writes) == 9
    check.click()
    panel.get_by_role("button", name="确认授权副本修复").click()
    expect(panel).to_contain_text("离线维护样本")
    panel.get_by_role("button", name="停止后续任务").click()
    expect(panel).to_contain_text("已停止")
    maintenance["rounds"][0]["rows"] = [
        {"id": agent, "phase": phase, "ticket": n, "state": "returned",
         "text": "合成回执", "tools": [], "input": 14, "output": 7, "ms": 340}
        for agent, phase, n in [
            ("kimi", "test", 1), ("codex", "test", 2), ("deepseek", "edit", 1),
            ("deepseek", "edit", 2),
        ]
    ]
    maintenance.update(
        changes=[{"file": FILES[0]}],
        authorization={"head": HEAD, "base": HASH, "at": 2},
        checks=[
            {"ticket": n, "stage": stage, "ok": stage != "before", "output": EVIDENCE,
             "hashes": {"maoe-1.test.mjs": HASH}}
            for n, stage in [(1, "before"), (1, "after"), (2, "replay"), (2, "final")]
        ],
    )
    for status, label in [("failed", "未完成"), ("interrupted", "已中断"),
                          ("complete", "自动检查结束")]:
        maintenance["status"] = status
        panel.get_by_role("button", name="刷新项目").click()
        expect(panel).to_contain_text(label)
        expect(panel.locator("textarea")).to_have_count(0)
        for blocked in ["批准方案", "从中断处恢复", "补充新要求", "核对下一轮", "按原方案纠错"]:
            expect(panel.get_by_role("button", name=blocked)).to_have_count(0)
    expect(panel).to_contain_text("fixture/isolated")
    expect(panel).to_contain_text("84 tokens")
    expect(panel).to_contain_text("修改前")
    expect(panel).to_contain_text("修改后")
    expect(panel).to_contain_text("回归")
    expect(panel).to_contain_text("最终复验")
    expect(panel).to_contain_text("故障 1 · 独立测试")
    expect(panel).to_contain_text("故障 2 · 修改")
    expect(panel).to_contain_text("副本最终复验通过")
    panel.get_by_text("两项故障 · 最终复验 · 通过", exact=True).click()
    panel.locator("summary:visible").filter(has_text="本次复验文件指纹").click()
    expect(panel.get_by_text("maoe-1.test.mjs　" + HASH, exact=True).last).to_be_visible()
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    expect(panel).not_to_contain_text("undefined")
    expect(panel).not_to_contain_text("历史尝试")
    assert not panel.locator("img,script,iframe").count()
    assert [x["action"] for x in writes[9:]] == ["maintain", "stop"] and not errors
    print("Synthetic maintenance, bounded goals, explicit license and read-only results passed.")

    refresh = panel.get_by_role("button", name="刷新项目")
    comparison = panel.locator("summary").filter(has_text="同一批问题，怎样审核更省")
    expect(comparison).to_have_count(0)
    # Only synthetic display fixtures, never performance evidence.
    maintenance["auditComparison"] = {
        "caseCount": 20, "recommended": "compact", "plans": [
            {"id": "parallel", "correct": 17, "falsePass": 1, "falseReject": 2,
             "unknown": 0, "tokens": 12345, "wallMs": 10876, "calls": 3, "models": PEOPLE},
            {"id": "serial", "correct": 18, "falsePass": 0, "falseReject": 1,
             "unknown": 1, "tokens": None, "wallMs": None, "calls": 2,
             "models": ["deepseek", "codex"]},
            {"id": "compact", "correct": 20, "falsePass": 0, "falseReject": 0,
             "unknown": 0, "tokens": 987, "wallMs": 5947, "calls": 1, "models": ["kimi"]},
        ],
    }
    refresh.click()
    expect(comparison).to_be_visible()
    details = comparison.locator("..")
    expect(details).not_to_have_attribute("open", "")
    before = len(project_requests)
    comparison.click()
    for label in ["并行审核", "串行审核", "精简审核", "DeepSeek、Kimi、Codex · 调用 3 次",
                  "正确 17 / 20 · 误放 1 · 误退 2 · 未判定 0", "未判定 1",
                  "Token 12,345 · 实际耗时 10.876 秒", "Token 未知 · 实际耗时 未知",
                  "只适用于相同的已知检查项", "不会替代独立验收"]:
        expect(details).to_contain_text(label)
    expect(details.get_by_text("本批推荐", exact=True)).to_be_visible()
    expect(details.get_by_role("button")).to_have_count(0)
    assert before == len(project_requests)
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    maintenance["auditComparison"]["recommended"] = None
    refresh.click()
    expect(details.get_by_text("本批推荐", exact=True)).to_have_count(0)
    comparison.click()
    print("Synthetic read-only audit comparison, unknown usage and recommendation passed.")

    # A partially connected team must not submit the next project draft.
    panel.get_by_role("button", name="全部项目").click()
    selector.select_option("Beta")
    field = panel.get_by_label("项目需求")
    field.fill("合成样本")
    submit = panel.get_by_role("button", name="核对调查范围")
    expect(submit).to_be_enabled()
    available = {"codex", "kimi"}
    refresh.click()
    expect(panel).to_contain_text("DeepSeek 未就绪")
    expect(submit).to_be_disabled()
    available = set(PEOPLE)
    refresh.click()
    expect(submit).to_be_enabled()
    expect(field).to_have_value("合成样本")
    assert not errors and len(writes) == 11
    print("Synthetic project selection and incomplete team controls passed.")
    browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请勿用 Python -O 关闭验收断言")
    try:
        with host() as url, sync_playwright() as p:
            smoke(p, url)
    except Exception as error:
        # Do not print a browser exception which could contain the signed URL.
        rows = [
            x.lineno for x in traceback.extract_tb(error.__traceback__) if x.filename == __file__
        ]
        raise SystemExit(f"project smoke failed at {rows}: {type(error).__name__}") from None
