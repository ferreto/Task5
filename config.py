import argparse
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def load_dotenv(path):
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def pre_parse_env_file(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--env-file", default=None)
    namespace, _ = parser.parse_known_args(argv)
    if namespace.env_file:
        path = Path(namespace.env_file).expanduser()
        return path if path.is_absolute() else (Path.cwd() / path)
    return BASE_DIR / ".env"


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def env_int(name, default):
    value = os.environ.get(name)
    return int(value) if value else default


def env_float(name, default):
    value = os.environ.get(name)
    return float(value) if value else default


def env_path(name, default):
    value = os.environ.get(name)
    if not value:
        return Path(default)
    path = Path(value).expanduser()
    return path if path.is_absolute() else (BASE_DIR / path)


def sanitize_filename(name):
    safe = "".join(
        c if c.isalnum() or c in "-_ " else "_" for c in (name or "")
    ).strip()
    return safe or "video"
