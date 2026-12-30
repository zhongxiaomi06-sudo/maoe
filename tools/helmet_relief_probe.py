"""Independent normal-tinted observation with exactly the landscape camera and GL checks."""

from pathlib import Path

import helmet_ground_probe as base
import helmet_landscape_probe as landscape

link = landscape.link
frame = landscape.frame
VIEWS = landscape.VIEWS
CODES = landscape.CODES
EXTRA = landscape.EXTRA


class Phase(landscape.Phase):
    def _observer(self):
        # Keep the old observer and bridge byte-for-byte available for audit.
        # Only this invocation receives the already-private normal matrix API.
        body = super()._observer().decode("utf-8")
        helper = Path(__file__).with_name("helmet-relief.js").read_text(encoding="utf-8")
        call = "await draw(Object.freeze({...lib,...visual}),group,originalContext)"
        tinted = ("await (\n" + helper + "\n)(Object.freeze({...lib,...visual,Matrix3:extra.Matrix3}),"
                  "group,originalContext,draw)")
        return base._inject(body, call, tinted).encode("utf-8")
