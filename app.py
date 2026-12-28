#!/usr/bin/env python3
"""Start SayAfterMe on this computer: python3 app.py [port]

On Render, which sets RENDER_EXTERNAL_HOSTNAME, it starts as a public copy instead.
"""

import logging
import os
import sys

from sayafterme import config, guard, keep_awake, server
from sayafterme.sarvam import SarvamClient


def choose_port(args: list, environ, public: bool) -> int:
    if args:
        return int(args[0])
    if public:
        return int(environ.get("PORT") or config.PUBLIC_PORT)
    return config.PORT


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    key = config.load_key()
    if not key:
        print(
            f"No key found. Add your key after {config.KEY_NAME}= in {config.ENV_FILE}"
        )
        return 2
    if config.key_problem(key):
        print(config.key_problem(key))
        return 2
    try:
        site = guard.site_from(os.environ)
    except guard.SetupError as error:
        print(error)
        return 2
    port = choose_port(sys.argv[1:], os.environ, public=site is not None)
    try:
        httpd = server.create_server(SarvamClient(key), port, site=site)
    except OSError as error:
        print(
            f"Could not use port {port}: {error.strerror}. Try: python3 app.py {port + 1}"
        )
        return 1
    address = site.origin if site else f"http://127.0.0.1:{port}"
    print(f"SayAfterMe is running at {address}  (Ctrl+C to stop)", flush=True)
    awake = keep_awake.start(site.host, os.environ) if site else None
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        if awake:
            awake.set()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
