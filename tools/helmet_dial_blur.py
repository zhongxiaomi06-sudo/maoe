"""One fixed cross-tab blur observation on the verified thermal package."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helmet_dial_blur_driver as driver  # noqa: E402
import helmet_dial_resume as ledger  # noqa: E402

_BLUR = ledger.Experiment("dial-blur", "dial-blurs", "BLUR", driver)


def handoff(store, key, release, req, guard, pipe):
    return ledger.observe(store, key, release, req, guard, pipe, _BLUR)


def execute(key, release, req):
    with ledger.h.controller_session(key, release) as (store, guard, pipe):
        return handoff(store, key, release, req, guard, pipe)


if __name__ == "__main__":
    sys.exit(ledger.h.main(execute))
