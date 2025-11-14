#!/usr/bin/env python3
import argparse
import socket
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import context_store as cs


def main() -> int:
    parser = argparse.ArgumentParser(description="Register or update a peer in context store")
    parser.add_argument("client_id", help="Client identifier (e.g., codex/trea)")
    parser.add_argument("session_id", help="Session identifier")
    parser.add_argument("role", help="Role (generator/reviewer/integrator)")
    parser.add_argument("capabilities", help="Comma-separated capabilities tags")
    parser.add_argument("--ip", default=None, help="Client IP")
    parser.add_argument("--agent", default="cli", help="User agent")
    args = parser.parse_args()

    ip = args.ip or socket.gethostbyname(socket.gethostname())
    cs.upsert_peer(args.client_id, args.session_id, ip, args.agent, args.role, args.capabilities)
    print("[peers] upserted", args.client_id, args.session_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
