"""Small Metabase API client. Standard library only."""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

STATE_FILE = Path(__file__).with_name(".state.json")


def load_env_file():
    """Read ../.env for values that are not already in the environment."""
    path = Path(__file__).resolve().parents[1] / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


class Metabase:
    def __init__(self, url=None):
        self.url = (url or os.environ.get("METABASE_URL", "http://localhost:3000")).rstrip("/")
        self.session = None

    def call(self, method, path, body=None):
        headers = {"Content-Type": "application/json"}
        if self.session:
            headers["X-Metabase-Session"] = self.session
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                text = response.read().decode()
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{method} {path} returned {error.code}: {error.read().decode()[:500]}") from error
        try:
            return json.loads(text)
        except ValueError:
            return text

    def wait_until_ready(self, timeout=300):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if self.call("GET", "/api/health").get("status") == "ok":
                    return
            except (OSError, RuntimeError, AttributeError):
                pass
            time.sleep(3)
        raise SystemExit(f"Metabase at {self.url} was not ready after {timeout} seconds.")

    def sign_in(self):
        """Create the first admin on a new instance; otherwise log in."""
        try:
            email, password = os.environ["METABASE_EMAIL"], os.environ["METABASE_PASSWORD"]
        except KeyError as missing:
            raise SystemExit(f"Set {missing} (see .env.example).")
        properties = self.call("GET", "/api/session/properties")
        if properties.get("has-user-setup"):
            result = self.call("POST", "/api/session", {"username": email, "password": password})
        else:
            result = self.call("POST", "/api/setup", {
                "token": properties["setup-token"],
                "user": {"first_name": "HRCM", "last_name": "Admin", "email": email, "password": password},
                "prefs": {"site_name": "HRCM Analytics"},
            })
        self.session = result["id"]
