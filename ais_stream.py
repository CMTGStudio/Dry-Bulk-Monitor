"""Shared settings for the Open Waters AIS stream (aisstream.io-compatible /v0/stream).

Used by coverage_test.py and tonnage_watch.py. AIS_TOKEN (an Open Waters personal
token, starting "ak1.") is read from the .env file next to this module, which is
gitignored, or from the environment.
"""

import os
import ssl
from pathlib import Path

import certifi
import websockets
from dotenv import load_dotenv

# Variables already set in the environment win over .env.
load_dotenv(Path(__file__).with_name(".env"))

# Open Waters speaks the same format aisstream.io used, so only the address changes.
API_URL = os.environ.get("AIS_URL", "wss://ais.openwaters.io/v0/stream")

# Open Waters asks every client to name itself with an app, version and a URL or email.
# Update this with SITE_URL in build_site.py when the custom domain goes live.
CONTACT_URL = "https://drycargoledger.vercel.app"

# Verify TLS against certifi's CA bundle: python.org builds on macOS ship without
# system certificates, which otherwise fails with CERTIFICATE_VERIFY_FAILED.
SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


def user_agent(tool, version="1.0"):
    return f"dry-cargo-ledger-{tool}/{version} ({CONTACT_URL})"


def token():
    return os.environ.get("AIS_TOKEN")


def connect(user_agent_header, url=None):
    """Open the stream; use as `async with connect(...) as ws`."""
    url = url or API_URL
    return websockets.connect(
        url, ping_interval=20, user_agent_header=user_agent_header,
        ssl=SSL_CONTEXT if url.startswith("wss://") else None,
    )
