"""Set up and run the project on your computer with one command:  python start.py

Creates .venv, installs packages, builds the SQLite database, loads the synthetic data,
scores it, asks you to create an admin login the first time, and starts the server.
"""
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("DEMO_ACCESS", "true")  # the data is synthetic
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
HAS_ADMIN = "from django.contrib.auth import get_user_model as m; print('ADMIN' if m().objects.filter(is_superuser=True).exists() else 'NONE')"


def run(*args):
    print("\n> " + " ".join(args), flush=True)
    if subprocess.run([str(PYTHON), *args], cwd=ROOT).returncode:
        sys.exit("That step failed. The message above says why.")


def main():
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is needed.")
    if not PYTHON.exists():
        print("Creating .venv")
        venv.create(ROOT / ".venv", with_pip=True)
    run("-m", "pip", "install", "-q", "-r", "requirements.txt")
    run("manage.py", "migrate", "--noinput")
    run("manage.py", "seed_data", "--if-outdated")
    run("manage.py", "run_ml", "--if-needed")
    found = subprocess.run([str(PYTHON), "manage.py", "shell", "-c", HAS_ADMIN], cwd=ROOT, capture_output=True, text=True)
    if "ADMIN" not in found.stdout:
        if os.environ.get("DJANGO_SUPERUSER_PASSWORD"):
            run("manage.py", "createsuperuser", "--noinput")
        else:
            print("\nChoose an admin login for this computer.")
            run("manage.py", "createsuperuser")
    print("\nApp:       http://127.0.0.1:8000/demo/\nAdmin:     http://127.0.0.1:8000/admin/\nAPI:       http://127.0.0.1:8000/api/")
    print("Press Ctrl+C to stop.")
    try:
        run("manage.py", "runserver")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
