"""Check two idle local MAOE labs. No business actions or external requests."""

import argparse
import http.client
import json
import subprocess
import sys
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

from lab import ROOT, binding, check


def request(port, cookie="", api="status", body=None, origin=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {
        "Cookie": cookie,
        "Content-Type": "application/json",
        "X-MAOE-Request": api,
        "Origin": "http://127.0.0.1:" + str(origin or port),
    }
    try:
        conn.request(
            "GET" if body is None else "POST",
            "/maoe/api/" + api,
            None if body is None else json.dumps(body),
            headers,
        )
        res = conn.getresponse()
        data = res.read()
        return res.status, json.loads(data) if res.status == 200 else None
    finally:
        conn.close()


@contextmanager
def launch(key):
    folder, _, home, record = binding(key)
    port = record["port"]
    entry = home / ".maoe-independent/lab-entry.url"
    check(not entry.exists(), "Existing entry")
    proc = subprocess.Popen(
        [str(folder / "启动.command"), "--no-open"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(250):
            check(proc.poll() is None, "Lab failed to start")
            if entry.is_file():
                break
            time.sleep(0.2)
        check(
            entry.is_file() and entry.resolve() == entry and entry.stat().st_mode & 0o777 == 0o600,
            "Missing private entry",
        )
        url = urlsplit(entry.read_text().strip())
        entry.unlink()
        check(
            url.hostname == "127.0.0.1" and url.port == port and url.scheme == "http", "Bad origin"
        )
        check(request(port)[0] in [401, 403], "Anonymous access")
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request("GET", url.path + "?" + url.query)
            res = conn.getresponse()
            check(res.status == 303, "Login failed")
            cookie = res.getheader("Set-Cookie").split(";", 1)[0]
            res.read()
        finally:
            conn.close()
        ok, data = request(port, cookie)
        check(ok == 200 and data.get("local") is False, "Wrong service")
        ok, data = request(port, cookie, "intake", {"action": "catalog"})
        check(ok == 200 and [p["id"] for p in data["projects"]] == [key], "Mixed catalog")
        check(request(port, cookie, "cards", {"action": "history"})[0] != 200, "Platform access")
        check(request(port, cookie, "projects", {"action": "pick"})[0] != 200, "Picker enabled")
        yield port, cookie
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise


def smoke(left, right):
    check(left != right, "Two different labs required")
    with launch(right) as (b, cb):
        with launch(left) as (a, ca):
            check(a != b, "Shared port")
            check(ca.split("=", 1)[0] != cb.split("=", 1)[0], "Cookie names collide")
            for port, own, foreign, other, origin in [(a, ca, cb, right, b), (b, cb, ca, left, a)]:
                check(request(port, ca + "; " + cb)[0] == 200, "Browser session collision")
                check(request(port, foreign)[0] in [401, 403], "Shared session")
                check(
                    request(port, own, "intake", {"action": "open", "id": other})[0] != 200,
                    "Mixed id",
                )
                check(
                    request(port, own, "intake", {"action": "catalog"}, origin)[0] == 403,
                    "Origin rejected incorrectly",
                )
            print(
                "Two sessions isolated. Cross-id, origin and foreign sessions denied.",
                flush=True,
            )
        check(request(b, cb)[0] == 200, "Peer stopped")
        with launch(left) as (new_port, _):
            check(new_port == a and request(b, cb)[0] == 200, "Peer lost session")
        print("Restart retained the lab port and the other live owner session.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left")
    parser.add_argument("right")
    args = parser.parse_args()
    try:
        smoke(args.left, args.right)
    except Exception as exc:
        # Never print browser login URLs or the contents of a project response.
        sys.exit(str(exc) if type(exc) is ValueError else type(exc).__name__)
