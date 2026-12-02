"""Settings from environment variables (see docker-compose.yml in the stacks repo)."""
import os
from pathlib import Path

DOCKER_URL = os.environ.get("DOCKER_URL", "http://socket-proxy:2375")
PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://prometheus:9090")
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
LINKS_FILE = Path(os.environ.get("LINKS_FILE", "/config/links.yml"))
# Help texts of the launcher tiles (long-press / detail), from the stacks repo: control/service-info.yml
SERVICE_INFO_FILE = Path(os.environ.get("SERVICE_INFO_FILE", "/config/service-info.yml"))
STATIC_DIR = Path(os.environ.get("STATIC_DIR", "/app/static"))

# Containers that the app never stops (it would cut off its own access).
# Restart is still allowed for them.
PROTECTED = {
    name.strip()
    for name in os.environ.get("PROTECTED_CONTAINERS", "control-app-1,control-socket-proxy-1,control-caddy-1,control-ts-1").split(",")
    if name.strip()
}

# Max log lines one request may ask for.
MAX_LOG_LINES = 1000

# Tailscale MagicDNS suffix: service addresses are https://<sidecar hostname>.<TAILNET_DOMAIN>
TAILNET_DOMAIN = os.environ.get("TAILNET_DOMAIN", "<tailnet>.ts.net")
