# Copyright (c) 2026 tbaur
#
# Licensed under the Apache License, Version 2.0
# See LICENSE file for full license text

"""Console entrypoint for `resonance`."""

from __future__ import annotations

import uvicorn

from app.config import get_settings
from app.logging import configure_logging


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        # Keep the JSON logging set up above. uvicorn's default config would
        # replace it with plain-text handlers on its own loggers.
        log_config=None,
        # uvicorn would believe X-Forwarded-For from any local process or tunnel. The
        # app reads those headers itself, and only from RESONANCE_TRUSTED_PROXIES.
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
