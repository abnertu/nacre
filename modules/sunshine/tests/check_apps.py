# pyright: standard
"""Give the isolated Sunshine instance a synthetic paired client."""

import http.client
import json
import ssl
import subprocess
import sys
import time
import xml.etree.ElementTree as xml
from pathlib import Path

CONFIG = Path.home() / ".config/sunshine"
CLIENT = CONFIG / "fixture-client"
ORIGINAL = {"env": {}, "apps": [{"name": "Fixture original"}]}
HOST_ID = "89bc7745-2b90-4d99-ab89-e8907f558126"
CLIENT_ID = "8b0352b6-898e-4b72-950b-d32057cc66e4"


def prepare():
    CONFIG.mkdir(parents=True, exist_ok=True)
    CLIENT.mkdir(mode=0o700)
    certificate = CLIENT / "cert.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-subj",
            "/CN=Fixture Moonlight",
            "-keyout",
            CLIENT / "key.pem",
            "-out",
            certificate,
            "-days",
            "2",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    config = "capture = x11\nencoder = software\nport = 48989\nupnp = disabled\n"
    (CONFIG / "sunshine.conf").write_text(config)
    (CONFIG / "apps.json").write_text(json.dumps(ORIGINAL))
    state = {
        "root": {
            "uniqueid": HOST_ID,
            "named_devices": [
                {
                    "name": "Fixture client",
                    "uuid": CLIENT_ID,
                    "cert": certificate.read_text(),
                    "enabled": True,
                }
            ],
        }
    }
    (CONFIG / "sunshine_state.json").write_text(json.dumps(state))


def applist(expected):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.load_cert_chain(CLIENT / "cert.pem", CLIENT / "key.pem")
    deadline = time.monotonic() + 55
    query = f"/applist?uniqueid={CLIENT_ID}&uuid={CLIENT_ID}"
    titles = []
    while time.monotonic() < deadline:
        connection = http.client.HTTPSConnection(
            "127.0.0.1", 48984, context=context, timeout=2
        )
        try:
            connection.request("GET", query)
            response = xml.fromstring(connection.getresponse().read())
            if response.get("status_code") != "200":
                raise RuntimeError("Sunshine refused the synthetic paired client")
            titles = [node.text for node in response.findall("./App/AppTitle")]
            if titles == [expected]:
                return
        except (OSError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        time.sleep(1)
    raise RuntimeError(f"Sunshine advertised {titles!r}, expected {[expected]!r}")


if sys.argv[1:] == ["prepare"]:
    prepare()
else:
    applist(sys.argv[1])
