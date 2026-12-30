"""Read-only link from an illustrated trial to its exact Airpress observation."""

import json
from pathlib import Path

import helmet_trial as trial

h = trial.h


def _snapshot(store, token):
    folder = store / "helmet" / "trials" / token
    chain = (store, folder.parent.parent, folder.parent, folder)
    # The caller holds both controller locks. Retain file identities across the
    # rebuild as well, so replacing a checked file with identical bytes fails.
    parents = tuple(trial.evidence._identity(h.lab.private(p))[:5] for p in chain)
    members = {"receipt.json", "game.zip"}
    h.check({p.name for p in folder.iterdir()} == members, "TRIAL_CONTENTS")
    return parents, {k: trial.evidence._identity(folder / k) for k in members}


def verify(store, key, release, binding, token, req):
    """Return current rebuilt bytes only after reconciling both historical records."""
    h.check(isinstance(store, Path) and store.is_absolute() and ".." not in store.parts
            and store.name == ".maoe-independent" and store.resolve(strict=True) == store,
            "TRIAL_SCOPE")
    h.check(type(key) is str and h.lab.ID.fullmatch(key) and key != "maoe", "TRIAL_INPUT")
    h.require_hash(token)
    h.require_hash(binding)
    h.check(type(req) is dict and set(req) == {"original", "sealed", "plans"}
            and type(req["sealed"]) is dict, "TRIAL_REQUEST")
    before = _snapshot(store, token)
    raw = h.regular(store / "helmet" / "trials" / token / "receipt.json", 65536)
    h.check(h.sha(raw) == token, "TRIAL_TOKEN")
    prior = json.loads(raw, object_pairs_hook=h.unique)
    h.check(type(prior) is dict and prior.get("scope") == "illustration"
            and h.canonical(prior) == raw, "TRIAL_METADATA")
    kept, source, seal = (prior.get(k) for k in ("release", "sourceRelease", "seal"))
    h.require_hash(seal)
    h.check(source != kept and kept != release and source != release, "TRIAL_VERSION")
    trial._history(kept, release)
    trial._history(source, kept)

    files, digest, size = trial._build("illustration", store, req)
    blob = h.archive.package(files)
    h.check(len(blob) == size and h.sha(blob) == digest, "TRIAL_ARCHIVE")
    observed = trial.evidence.verify_observation(
        store, key, binding, "illustration", source, seal, req, files, digest, size)
    expected = dict(schema=1, scope="illustration", release=kept, sourceRelease=source,
                    seal=seal, observation=observed, zip=digest, bytes=size,
                    files=h.fingerprint(files), privateOnly=True, accepted=False,
                    executed=False, submitted=False, rightsVerified=False, modelCalls=0)
    # Canonical bytes distinguish false from 0 and reject extra fields.
    h.check(h.canonical(expected) == raw, "TRIAL_METADATA")
    trial.storage.persist(store, token, expected, blob, create=False)
    h.check(_snapshot(store, token) == before, "TRIAL_CHANGED")
    return files, expected
