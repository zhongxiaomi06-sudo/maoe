"""Read-only verification of a sealed two-view observation from a trusted release."""

import re
from pathlib import Path

import helmet_collection as collection

h = collection.h


def _identity(path):
    st = path.lstat()
    return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_nlink,
            st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _snapshot(store, folder, path, claim, seal):
    # The live controller holds both locks. Also reject replacements while
    # scanning the old evidence, including a frame replaced after its read.
    parents = tuple(_identity(h.lab.private(p))[:4] for p in (store, folder.parent, folder))
    h.check(h.regular(claim, 64) == seal.encode(), "TRIAL_CLAIM")
    directory = _identity(h.lab.private(path))
    return parents, _identity(claim), directory, {p.name: _identity(p) for p in path.iterdir()}


def verify_observation(store, key, binding, scope, source_release, seal,
                       request, files, digest, size) -> str:
    """Verify the historical receipt, never issuing a session or replaying a plan.

    The caller pins the source release, validates the route, rebuilds the package
    and holds the current controller's locks. Only the old report digest leaves
    this function. No verification flags are transferred to the current release.
    """
    h.check(isinstance(store, Path) and store.is_absolute() and store.name == ".maoe-independent"
            and type(key) is str and h.lab.ID.fullmatch(key) and key != "maoe"
            and scope in ("book", "illustration")
            and type(source_release) is str and re.fullmatch("[a-f0-9]{40}", source_release)
            and all(type(v) is str and h.HEX.fullmatch(v) for v in (binding, seal, digest))
            and type(size) is int and size > 0 and type(files) is dict and files
            and all(type(k) is str and type(v) is bytes for k, v in files.items())
            and type(request) is dict and "confirm" not in request and "audit" not in request,
            "TRIAL_INPUT")
    plans = request.get("plans")
    h.check(type(plans) is list and len(plans) == 2
            and all(type(p) is dict and type(p.get("steps")) is list and p["steps"] for p in plans),
            "TRIAL_PLANS")
    try:
        manifest = dict(schema=1, scope=scope, project=key, release=source_release,
                        binding=binding, source=h.sha(h.canonical(request)),
                        zip=digest, files=h.fingerprint(files), plans=plans)
        expected = h.sha(h.canonical(manifest))
        tag = h.observation_key(key, source_release, digest, plans)
    except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
        raise ValueError("TRIAL_INPUT") from None
    h.check(expected == seal, "TRIAL_SEAL")
    common = dict(seal=seal, scope=scope, release=source_release, zip=digest,
                  bytes=size, files=len(files), privateOnly=True, accepted=False,
                  modelCalls=0, submitted=False)
    folder = store / "helmet" / (scope + "s")
    path, claim = folder / seal, folder / (tag + ".claim")
    try:
        before = _snapshot(store, folder, path, claim, seal)
        result = collection.audit(path, manifest, common)
        # audit verifies canonical bytes and adds ephemeral verification flags.
        # Rebuild only the persisted body, using the original release.
        raw = h.canonical(collection.report(common, result["views"]))
        receipt = h.sha(raw)
        stable = (h.regular(path / "receipt.sha256", 64) == receipt.encode()
                  and before == _snapshot(store, folder, path, claim, seal))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError,
            OverflowError, RuntimeError):
        raise ValueError("TRIAL_EVIDENCE") from None
    h.check(stable, "TRIAL_CHANGED")
    h.check(result["verified"] is True and result["status"] == "observed"
            and all(view["ok"] is True for view in result["views"]), "TRIAL_INCOMPLETE")
    return receipt
