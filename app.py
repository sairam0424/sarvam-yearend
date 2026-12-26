#!/usr/bin/env python3
"""Start SayAfterMe on this computer: python3 app.py [port]"""

import logging
import sys

from sayafterme import config, server
from sayafterme.sarvam import SarvamClient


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
    port = int(sys.argv[1]) if len(sys.argv) > 1 else config.PORT
    try:
        httpd = server.create_server(SarvamClient(key), port)
    except OSError as error:
        print(
            f"Could not use port {port}: {error.strerror}. Try: python3 app.py {port + 1}"
        )
        return 1
    print(f"SayAfterMe is running at http://127.0.0.1:{port}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
