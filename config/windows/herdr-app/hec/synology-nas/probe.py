"""Check TCP reachability only. Run on demand from the registered WSL Core."""

from datetime import datetime, timezone
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path
import socket

PRIVATE_NETWORKS = tuple(IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def probe(host):
    address = IPv4Address(host)
    if not any(address in network for network in PRIVATE_NETWORKS):
        raise ValueError("Configure a private IPv4 endpoint.")
    ports = {}
    for name, port in (("DSM", 5000), ("SMB", 445)):
        try:
            with socket.create_connection((str(address), port), timeout=0.8):
                ports[name] = True
        except OSError:
            ports[name] = False
    return {"ports": ports, "checkedAt": datetime.now(timezone.utc).isoformat()}


if __name__ == "__main__":
    try:
        config = json.loads(Path(__file__).with_name("local.json").read_text(encoding="utf-8"))
        print(json.dumps(probe(config["host"])))
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit("TCP check unavailable. Verify private NAS configuration.") from None
