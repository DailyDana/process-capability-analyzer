"""SPC / Process Capability Analyzer.

A modular, technically credible Statistical Process Control (SPC) and process
capability analysis tool for manufacturing engineering.

The package is organized in layers with one-directional dependencies:

    ui  ->  services  ->  (interpret, capability, spc, charts, reporting)
                       ->  statistics  ->  data
                       ->  data

The core domain (``data``, ``statistics``, ``spc``, ``capability``,
``interpret``) is pure and I/O-free so it stays fully unit-testable.
"""

import time as _time

__version__ = "0.6.0"  # keep in step with pyproject.toml (a test checks it)

#: When this package was imported; app.ui.fresh_modules compares it with the
#: source files to find modules a hosted process kept from an older push.
_IMPORTED_AT: float = _time.time()
