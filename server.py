#!/usr/bin/env python3
"""tutor Chatbot: free local IGCSE/A Level maths and science tutor."""
from __future__ import annotations

import base64
import hashlib
import http.client
import hmac
import json
import os
import platform
import re
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from fractions import Fraction
from functools import reduce
from html import unescape
from html.parser import HTMLParser
from math import gcd, log10, sqrt
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default as email_policy
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
VENDOR_DIR = ROOT / "vendor"
if VENDOR_DIR.is_dir():
    sys.path.insert(0, str(VENDOR_DIR))


def load_env_file(path: Path) -> None:
    """Load a small .env file without an external dependency."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env_file(ROOT / ".env")

HOST = os.environ.get("TUTOR_CHATBOT_HOST", os.environ.get("CALMCALC_HOST", "127.0.0.1"))
PORT = int(os.environ.get("TUTOR_CHATBOT_PORT", os.environ.get("CALMCALC_PORT", "8765")))
DATA_DIR = Path(os.environ.get("TUTOR_CHATBOT_DATA_DIR", os.environ.get("CALMCALC_DATA_DIR", str(ROOT / "local_data")))).resolve()
STORAGE_DIR = DATA_DIR / "storage"
CHAT_MEMORY_DIR = DATA_DIR / "chat_memory"
PROFILE_PATH = DATA_DIR / "profile.json"  # legacy single-user profile
PROFILES_PATH = DATA_DIR / "profiles.json"
INDEX_PATH = DATA_DIR / "files.json"
DEVICE_BINDING_PATH = DATA_DIR / "device_binding.json"
DEVICE_SECRET_PATH = DATA_DIR / ".device_binding_secret"
STUDY_PACK_DIR = ROOT / "study_pack"
STUDY_GUIDES_PATH = STUDY_PACK_DIR / "topic_guides.json"
STUDY_FORMULAS_PATH = STUDY_PACK_DIR / "formula_registry.json"
STUDY_MANIFEST_PATH = STUDY_PACK_DIR / "manifest.json"
STUDY_PRACTICE_DB = STUDY_PACK_DIR / "practice_bank.sqlite3"
STUDY_PDF_DIR = STUDY_PACK_DIR / "pdfs"
MAX_STORAGE_BYTES = 1536 * 1024 * 1024
STORAGE_WARNING_BYTES = 600 * 1024 * 1024
MAX_UPLOAD_BATCH_MB = 25
MAX_UPLOAD_BATCH_BYTES = MAX_UPLOAD_BATCH_MB * 1024 * 1024
MAX_UPLOAD_FILES = 3
MAX_REQUEST_BYTES = 12 * 1024 * 1024
SESSION_TTL_SECONDS = 12 * 60 * 60
MAX_LOCAL_PROFILES = 20
PIN_PBKDF2_ROUNDS = 120_000
MAX_LIVE_CHATS = 8
WEB_SEARCH_LIMIT = 4
WEB_SEARCH_TTL_SECONDS = 12 * 60 * 60
SEARXNG_URL = os.environ.get("TUTOR_SEARXNG_URL", "").strip().rstrip("/")
DNS_FALLBACK_ENABLED = os.environ.get("TUTOR_DNS_FALLBACK", "1").strip().lower() not in {"0", "false", "no", "off"}
SEARCH_PROVIDER_ORDER = tuple(
    item.strip().lower()
    for item in os.environ.get("TUTOR_SEARCH_PROVIDERS", "searxng,duckduckgo,wikipedia").split(",")
    if item.strip()
)

# Performance profile for a low-power dual-core Windows laptop with 4 GB RAM.
MAX_SERVER_WORKERS = max(2, min(6, int(os.environ.get("TUTOR_MAX_WORKERS", "4"))))
PRACTICE_DB_CACHE_KIB = max(1024, min(8192, int(os.environ.get("TUTOR_DB_CACHE_KIB", "4096"))))
PDF_TEXT_MAX_CHARS = max(20_000, min(120_000, int(os.environ.get("TUTOR_PDF_TEXT_CHARS", "80000"))))
HARDWARE_PROFILE = "Low-power dual-core / 4 GB RAM"

DATA_DIR.mkdir(parents=True, exist_ok=True)
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
CHAT_MEMORY_DIR.mkdir(parents=True, exist_ok=True)


def default_secondary_binding_dir() -> Path:
    system = platform.system().lower()
    if system == "windows":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "TutorChatbot"
    if system == "darwin":
        return Path.home() / "Library" / "Application Support" / "TutorChatbot"
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "tutor-chatbot"


SECONDARY_BINDING_DIR = Path(
    os.environ.get("TUTOR_CHATBOT_BINDING_DIR", str(default_secondary_binding_dir()))
).expanduser().resolve()
SECONDARY_BINDING_PATH = SECONDARY_BINDING_DIR / "device_binding.json"
SECONDARY_SECRET_PATH = SECONDARY_BINDING_DIR / ".device_binding_secret"

SESSIONS: dict[str, dict[str, Any]] = {}
SESSIONS_LOCK = threading.Lock()
FILES_LOCK = threading.Lock()
PROFILES_LOCK = threading.Lock()
WEB_SEARCH_LOCK = threading.Lock()
WEB_SEARCH_USAGE: dict[tuple[str, str], dict[str, float | int]] = {}
LIVE_CHAT_LOCK = threading.Lock()
LIVE_CHATS: dict[str, dict[str, float]] = {}
CHAT_MEMORY_LOCK = threading.Lock()
STUDY_GUIDES_CACHE: dict[str, Any] | None = None
STUDY_FORMULAS_CACHE: dict[str, Any] | None = None

PUBLIC_STATIC_FILES = {
    "/",
    "/index.html",
    "/app.js",
    "/styles.css",
    "/app-icon.svg",
    "/periodic_table.json",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def json_bytes(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def read_json_file(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return fallback


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def load_study_guides() -> dict[str, Any]:
    global STUDY_GUIDES_CACHE
    if STUDY_GUIDES_CACHE is None:
        raw = read_json_file(STUDY_GUIDES_PATH, {})
        STUDY_GUIDES_CACHE = raw if isinstance(raw, dict) else {}
    return STUDY_GUIDES_CACHE


def load_study_formulas() -> dict[str, Any]:
    global STUDY_FORMULAS_CACHE
    if STUDY_FORMULAS_CACHE is None:
        raw = read_json_file(STUDY_FORMULAS_PATH, {})
        STUDY_FORMULAS_CACHE = raw if isinstance(raw, dict) else {}
    return STUDY_FORMULAS_CACHE


def study_pack_summary() -> dict[str, Any]:
    manifest = read_json_file(STUDY_MANIFEST_PATH, {})
    if not isinstance(manifest, dict):
        manifest = {}
    total_bytes = 0
    if STUDY_PACK_DIR.is_dir():
        for path in STUDY_PACK_DIR.rglob("*"):
            if path.is_file():
                try:
                    total_bytes += path.stat().st_size
                except OSError:
                    pass
    return {
        "available": STUDY_PRACTICE_DB.is_file(),
        "bytes": total_bytes,
        "practice_questions": int(manifest.get("practice_questions", 0) or 0),
        "scope": str(manifest.get("scope", "IGCSE, AS and A Level STEM")),
        "pdfs": list(manifest.get("pdfs", [])) if isinstance(manifest.get("pdfs"), list) else [],
        "pages": list(manifest.get("pages", [])) if isinstance(manifest.get("pages"), list) else [],
    }


def get_practice_questions(filter_name: str = "all", limit: int = 12) -> list[dict[str, Any]]:
    """Return a small random-looking sample without sorting the entire 75 MB database."""
    if not STUDY_PRACTICE_DB.is_file():
        return []
    limit = max(1, min(int(limit), 24))
    filter_key = filter_name.strip().lower()
    subject_map = {"maths": "Mathematics", "mathematics": "Mathematics", "physics": "Physics", "chemistry": "Chemistry", "biology": "Biology"}
    clauses: list[str] = []
    params: list[Any] = []
    if filter_key in subject_map:
        clauses.append("subject = ?")
        params.append(subject_map[filter_key])
    elif filter_key == "igcse":
        clauses.append("level = 'IGCSE'")
    elif filter_key in {"alevel", "as", "as level", "a level"}:
        clauses.append("level IN ('AS Level', 'A Level')")

    fields = "subject, level, topic, title, question, solution, answer, difficulty"
    connection = sqlite3.connect(
        f"file:{STUDY_PRACTICE_DB}?mode=ro&immutable=1",
        uri=True,
        timeout=1.5,
        cached_statements=24,
    )
    try:
        connection.execute("PRAGMA query_only=ON")
        connection.execute(f"PRAGMA cache_size=-{PRACTICE_DB_CACHE_KIB}")
        connection.execute("PRAGMA temp_store=MEMORY")
        connection.execute("PRAGMA mmap_size=0")
        max_id = int(connection.execute("SELECT COALESCE(MAX(id), 0) FROM practice_questions").fetchone()[0])
        if max_id <= 0:
            return []
        pivot = secrets.randbelow(max_id) + 1

        def select_half(operator: str, order: str, remaining: int) -> list[tuple[Any, ...]]:
            local_clauses = list(clauses)
            local_clauses.append(f"id {operator} ?")
            where = "WHERE " + " AND ".join(local_clauses)
            local_params = [*params, pivot, remaining]
            query = f"SELECT {fields} FROM practice_questions {where} ORDER BY id {order} LIMIT ?"
            return connection.execute(query, local_params).fetchall()

        rows = select_half(">=", "ASC", limit)
        if len(rows) < limit:
            rows.extend(select_half("<", "ASC", limit - len(rows)))
    finally:
        connection.close()

    output = []
    for subject, level, topic, title, question, solution, answer, difficulty in rows:
        output.append({
            "subject": subject,
            "level": level,
            "topic": topic,
            "title": title,
            "question": question,
            "solution": solution,
            "answer": answer,
            "difficulty": difficulty,
            "tag": f"{level} {subject}",
            "categories": [subject.lower().replace("mathematics", "maths"), "igcse" if level == "IGCSE" else "alevel"],
        })
    return output


def _chat_memory_path(session_token: str, chat_id: str) -> Path:
    session_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()[:24]
    safe_chat_id = re.sub(r"[^A-Za-z0-9_-]", "", chat_id)[:100]
    if not safe_chat_id:
        raise ValueError("A valid chat ID is required.")
    return CHAT_MEMORY_DIR / f"{session_hash}_{safe_chat_id}.json"


def save_chat_memory(session_token: str, chat_id: str, history: list[dict[str, Any]]) -> None:
    cleaned: list[dict[str, str]] = []
    for item in history[-24:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", "")).strip().lower()
        text = str(item.get("text", "")).strip()
        if role not in {"user", "assistant"} or not text:
            continue
        cleaned.append({"role": role, "text": text[:12_000]})
    path = _chat_memory_path(session_token, chat_id)
    with CHAT_MEMORY_LOCK:
        atomic_write_json(path, {"updated_at": now_iso(), "history": cleaned})


def load_chat_memory(session_token: str, chat_id: str) -> list[dict[str, str]]:
    path = _chat_memory_path(session_token, chat_id)
    with CHAT_MEMORY_LOCK:
        raw = read_json_file(path, {})
    history = raw.get("history", []) if isinstance(raw, dict) else []
    return [item for item in history if isinstance(item, dict)][-24:]


def normalize_identifier(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value).upper()


def run_command(command: list[str], timeout: float = 4.0) -> str:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return (result.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def raw_machine_id() -> str:
    system = platform.system().lower()
    candidates: list[str] = []

    if system == "windows":
        ps = run_command([
            "powershell", "-NoProfile", "-Command",
            "(Get-CimInstance Win32_ComputerSystemProduct).UUID",
        ])
        candidates.append(ps)
        candidates.append(run_command(["wmic", "csproduct", "get", "uuid"]))
    elif system == "darwin":
        output = run_command(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"])
        match = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', output)
        if match:
            candidates.append(match.group(1))
    else:
        for path in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
            try:
                candidates.append(path.read_text(encoding="utf-8").strip())
            except OSError:
                pass

    candidates.extend([platform.node(), hex(uuid.getnode())])
    for candidate in candidates:
        cleaned = candidate.strip()
        if not cleaned:
            continue
        lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
        for line in reversed(lines):
            if line.lower() not in {"uuid", "serialnumber"} and len(normalize_identifier(line)) >= 8:
                return line
    return "unknown-local-computer"


RAW_MACHINE_ID = raw_machine_id()


def derive_app_device_id(raw_id: str) -> str:
    digest = hashlib.sha256(("TutorChatbot-Local-v1|" + normalize_identifier(raw_id)).encode("utf-8")).hexdigest()[:20].upper()
    groups = [digest[i:i + 4] for i in range(0, len(digest), 4)]
    return "CC-" + "-".join(groups)


APP_DEVICE_ID = derive_app_device_id(RAW_MACHINE_ID)


def computer_id_matches(entered: str) -> bool:
    """Compatibility check for older clients; the server never trusts this value alone."""
    if hmac.compare_digest(normalize_identifier(entered), normalize_identifier(APP_DEVICE_ID)):
        return True
    return hmac.compare_digest(normalize_identifier(derive_app_device_id(entered)), normalize_identifier(APP_DEVICE_ID))


def _valid_machine_identifier(value: str) -> str:
    cleaned = value.strip().strip("{}")
    normalized = normalize_identifier(cleaned)
    rejected = {
        "", "UNKNOWN", "NONE", "NULL", "DEFAULTSTRING", "TOBEFILLEDBYOEM",
        "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF", "00000000000000000000000000000000",
    }
    if normalized in rejected or len(normalized) < 8:
        return ""
    return cleaned


def collect_machine_identifiers() -> dict[str, str]:
    """Collect stable identifiers locally. Raw values are never written to disk or sent to the UI."""
    system = platform.system().lower()
    identifiers: dict[str, str] = {}

    def add(name: str, value: str) -> None:
        valid = _valid_machine_identifier(value)
        if valid:
            identifiers[name] = valid

    if system == "windows":
        try:
            import winreg  # type: ignore
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                add("windows_machine_guid", str(winreg.QueryValueEx(key, "MachineGuid")[0]))
        except (ImportError, OSError, PermissionError):
            pass
        add("windows_product_uuid", run_command([
            "powershell", "-NoProfile", "-Command",
            "(Get-CimInstance Win32_ComputerSystemProduct).UUID",
        ]))
        add("windows_bios_serial", run_command([
            "powershell", "-NoProfile", "-Command",
            "(Get-CimInstance Win32_BIOS).SerialNumber",
        ]))
    elif system == "darwin":
        output = run_command(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"] )
        match = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', output)
        if match:
            add("mac_platform_uuid", match.group(1))
        serial_match = re.search(r'"IOPlatformSerialNumber"\s*=\s*"([^"]+)"', output)
        if serial_match:
            add("mac_platform_serial", serial_match.group(1))
    else:
        for name, path in (
            ("linux_machine_id", Path("/etc/machine-id")),
            ("linux_dbus_machine_id", Path("/var/lib/dbus/machine-id")),
            ("linux_product_uuid", Path("/sys/class/dmi/id/product_uuid")),
            ("linux_product_serial", Path("/sys/class/dmi/id/product_serial")),
        ):
            try:
                add(name, path.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                pass

    add("host_name", platform.node())
    node = uuid.getnode()
    if not (node & (1 << 40)):  # locally administered/random MACs are not stable enough
        add("hardware_node", f"{node:012x}")
    return identifiers


def _identifier_hashes(identifiers: dict[str, str]) -> dict[str, str]:
    return {
        name: hashlib.sha256(("TutorChatbot-Hardware-v2|" + name + "|" + normalize_identifier(value)).encode("utf-8")).hexdigest()
        for name, value in identifiers.items()
    }


def _binding_without_signature(binding: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in binding.items() if key != "signature"}


def _binding_signature(binding: dict[str, Any], secret: str) -> str:
    payload = json.dumps(_binding_without_signature(binding), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hmac.new(bytes.fromhex(secret), payload, hashlib.sha256).hexdigest()


def _write_private_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(value, encoding="utf-8")
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    temp.replace(path)


def _load_or_create_binding_secret() -> tuple[str, str]:
    secrets_found: list[str] = []
    for path in (DEVICE_SECRET_PATH, SECONDARY_SECRET_PATH):
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if re.fullmatch(r"[0-9a-fA-F]{64}", value):
            secrets_found.append(value.lower())
    if len(set(secrets_found)) > 1:
        return "", "tampered"
    secret = secrets_found[0] if secrets_found else secrets.token_hex(32)
    for path in (DEVICE_SECRET_PATH, SECONDARY_SECRET_PATH):
        try:
            _write_private_text(path, secret)
        except OSError:
            return "", "storage_error"
    return secret, "ok"


def _bindings_equal(first: dict[str, Any], second: dict[str, Any]) -> bool:
    return hmac.compare_digest(
        json.dumps(first, sort_keys=True, separators=(",", ":"), ensure_ascii=True),
        json.dumps(second, sort_keys=True, separators=(",", ":"), ensure_ascii=True),
    )


def _binding_matches_current_device(binding: dict[str, Any], current_hashes: dict[str, str]) -> bool:
    stored = binding.get("identifier_hashes", {})
    if not isinstance(stored, dict):
        return False
    strong_sources = {
        "windows_machine_guid", "windows_product_uuid", "windows_bios_serial",
        "mac_platform_uuid", "mac_platform_serial",
        "linux_machine_id", "linux_dbus_machine_id", "linux_product_uuid", "linux_product_serial",
    }
    shared_strong = strong_sources.intersection(stored).intersection(current_hashes)
    if shared_strong:
        return any(hmac.compare_digest(str(stored[name]), current_hashes[name]) for name in shared_strong)
    shared_fallback = {"host_name", "hardware_node"}.intersection(stored).intersection(current_hashes)
    if not shared_fallback:
        return hmac.compare_digest(str(binding.get("device_id", "")), APP_DEVICE_ID)
    matches = sum(hmac.compare_digest(str(stored[name]), current_hashes[name]) for name in shared_fallback)
    required = 2 if len(shared_fallback) >= 2 else 1
    return matches >= required


def initialize_device_binding() -> dict[str, Any]:
    """Enroll this installation once, then reject it when moved to a different machine."""
    current_hashes = _identifier_hashes(collect_machine_identifiers())
    secret, secret_status = _load_or_create_binding_secret()
    if secret_status != "ok":
        return {"ok": False, "status": secret_status, "device_id": APP_DEVICE_ID}

    local = read_json_file(DEVICE_BINDING_PATH, None)
    secondary = read_json_file(SECONDARY_BINDING_PATH, None)
    local = local if isinstance(local, dict) else None
    secondary = secondary if isinstance(secondary, dict) else None

    if local is not None and secondary is not None and not _bindings_equal(local, secondary):
        return {"ok": False, "status": "tampered", "device_id": APP_DEVICE_ID}

    binding = local or secondary
    enrolled_now = False
    if binding is None:
        binding = {
            "version": 2,
            "device_id": APP_DEVICE_ID,
            "platform": platform.system(),
            "install_id": secrets.token_hex(16),
            "created_at": now_iso(),
            "identifier_hashes": current_hashes,
        }
        binding["signature"] = _binding_signature(binding, secret)
        enrolled_now = True

    signature = str(binding.get("signature", ""))
    if not signature or not hmac.compare_digest(signature, _binding_signature(binding, secret)):
        return {"ok": False, "status": "tampered", "device_id": APP_DEVICE_ID}

    try:
        atomic_write_json(DEVICE_BINDING_PATH, binding)
        atomic_write_json(SECONDARY_BINDING_PATH, binding)
    except OSError:
        return {"ok": False, "status": "storage_error", "device_id": APP_DEVICE_ID}

    matches = _binding_matches_current_device(binding, current_hashes)
    return {
        "ok": matches,
        "status": "enrolled" if enrolled_now and matches else ("bound" if matches else "mismatch"),
        "device_id": APP_DEVICE_ID,
        "bound_device_id": str(binding.get("device_id", "")),
        "created_at": str(binding.get("created_at", "")),
        "platform": platform.system(),
    }


DEVICE_BINDING_STATE = initialize_device_binding()


def device_binding_ok() -> bool:
    return bool(DEVICE_BINDING_STATE.get("ok"))


def normalized_email(value: str) -> str:
    return value.strip().lower()


def normalized_phone(value: str) -> str:
    return re.sub(r"[^0-9+]", "", value.strip())


def identity_hash(value: str) -> str:
    """Keyed one-way contact hash; raw email/phone values are never stored."""
    return hmac.new(_device_secret_bytes(), ("TutorChatbot-contact-v2|" + value).encode("utf-8"), hashlib.sha256).hexdigest()


def validate_email(value: str) -> bool:
    return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value))


def validate_phone(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    return 7 <= len(digits) <= 15


def normalize_chatbot_id(value: str) -> str:
    compact = re.sub(r"[^A-Za-z0-9]", "", value).upper()
    if compact.startswith("TCB"):
        compact = compact[3:]
    if len(compact) != 16 or not re.fullmatch(r"[A-Z2-7]{16}", compact):
        return ""
    return "TCB-" + "-".join(compact[index:index + 4] for index in range(0, 16, 4))


def _device_secret_bytes() -> bytes:
    for path in (DEVICE_SECRET_PATH, SECONDARY_SECRET_PATH):
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if re.fullmatch(r"[0-9a-fA-F]{64}", value):
            return bytes.fromhex(value)
    raise RuntimeError("Device binding secret is unavailable.")


def generate_chatbot_id(profile_uuid: str) -> str:
    payload = f"TutorChatbot-User-v1|{APP_DEVICE_ID}|{profile_uuid}".encode("utf-8")
    encoded = base64.b32encode(hmac.new(_device_secret_bytes(), payload, hashlib.sha256).digest()[:10]).decode("ascii").rstrip("=")
    return normalize_chatbot_id("TCB-" + encoded[:16])


def validate_display_name(value: str) -> bool:
    cleaned = value.strip()
    return 1 <= len(cleaned) <= 50 and not any(ord(ch) < 32 for ch in cleaned)


def validate_pin(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9]{6,12}", value))


def _credential_hash(value: str, salt_hex: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", value.encode("utf-8"), bytes.fromhex(salt_hex), PIN_PBKDF2_ROUNDS).hex()


def _credential_matches(value: str, salt_hex: str, expected_hash: str) -> bool:
    try:
        actual = _credential_hash(value, salt_hex)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected_hash)


def _profile_without_signature(profile: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in profile.items() if key != "signature"}


def _profile_signature(profile: dict[str, Any]) -> str:
    payload = json.dumps(_profile_without_signature(profile), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hmac.new(_device_secret_bytes(), payload, hashlib.sha256).hexdigest()


def _profile_is_valid(profile: dict[str, Any]) -> bool:
    signature = str(profile.get("signature", ""))
    chatbot_id = normalize_chatbot_id(str(profile.get("chatbot_id", "")))
    expected_id = generate_chatbot_id(str(profile.get("profile_uuid", ""))) if profile.get("profile_uuid") else ""
    return bool(
        signature
        and chatbot_id
        and hmac.compare_digest(chatbot_id, expected_id)
        and hmac.compare_digest(str(profile.get("device_id", "")), APP_DEVICE_ID)
        and hmac.compare_digest(signature, _profile_signature(profile))
    )


def _load_profiles_unlocked() -> list[dict[str, Any]]:
    data = read_json_file(PROFILES_PATH, {"version": 1, "profiles": []})
    items = data.get("profiles", []) if isinstance(data, dict) else []
    return [item for item in items if isinstance(item, dict) and _profile_is_valid(item)]


def load_profiles() -> list[dict[str, Any]]:
    with PROFILES_LOCK:
        return _load_profiles_unlocked()


def _save_profiles_unlocked(profiles: list[dict[str, Any]]) -> None:
    atomic_write_json(PROFILES_PATH, {"version": 1, "profiles": profiles, "updated_at": now_iso()})
    try:
        os.chmod(PROFILES_PATH, 0o600)
    except OSError:
        pass


def find_profile(chatbot_id: str) -> dict[str, Any] | None:
    normalized = normalize_chatbot_id(chatbot_id)
    if not normalized:
        return None
    for profile in load_profiles():
        if hmac.compare_digest(str(profile.get("chatbot_id", "")), normalized):
            return profile
    return None


def _new_recovery_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(20))
    return "-".join(raw[index:index + 5] for index in range(0, 20, 5))


def create_local_profile(display_name: str, pin: str, email: str = "", phone: str = "") -> tuple[dict[str, Any], str]:
    display_name = display_name.strip()
    email = normalized_email(email)
    phone = normalized_phone(phone)
    if not validate_display_name(display_name):
        raise ValueError("Enter a display name between 1 and 50 characters.")
    if not validate_pin(pin):
        raise ValueError("Choose a PIN containing 6 to 12 digits.")
    if email and not validate_email(email):
        raise ValueError("Enter a valid email address or leave it blank.")
    if phone and not validate_phone(phone):
        raise ValueError("Enter a valid phone number with 7 to 15 digits or leave it blank.")

    with PROFILES_LOCK:
        profiles = _load_profiles_unlocked()
        if len(profiles) >= MAX_LOCAL_PROFILES:
            raise ValueError(f"This computer already has the maximum of {MAX_LOCAL_PROFILES} local users.")
        profile_uuid = uuid.uuid4().hex
        chatbot_id = generate_chatbot_id(profile_uuid)
        pin_salt = secrets.token_hex(16)
        recovery_code = _new_recovery_code()
        recovery_salt = secrets.token_hex(16)
        profile = {
            "version": 2,
            "profile_uuid": profile_uuid,
            "chatbot_id": chatbot_id,
            "device_id": APP_DEVICE_ID,
            "display_name": display_name,
            "pin_salt": pin_salt,
            "pin_hash": _credential_hash(pin, pin_salt),
            "recovery_salt": recovery_salt,
            "recovery_hash": _credential_hash(recovery_code, recovery_salt),
            "email_hash": identity_hash(email) if email else "",
            "phone_hash": identity_hash(phone) if phone else "",
            "email_present": bool(email),
            "phone_present": bool(phone),
            "contact_verified": False,
            "created_at": now_iso(),
            "last_login_at": now_iso(),
        }
        profile["signature"] = _profile_signature(profile)
        profiles.append(profile)
        _save_profiles_unlocked(profiles)
    return profile, recovery_code


def update_profile_pin(chatbot_id: str, recovery_code: str, new_pin: str) -> dict[str, Any] | None:
    normalized = normalize_chatbot_id(chatbot_id)
    if not normalized or not validate_pin(new_pin):
        return None
    with PROFILES_LOCK:
        profiles = _load_profiles_unlocked()
        for index, profile in enumerate(profiles):
            if not hmac.compare_digest(str(profile.get("chatbot_id", "")), normalized):
                continue
            if not _credential_matches(recovery_code.strip().upper(), str(profile.get("recovery_salt", "")), str(profile.get("recovery_hash", ""))):
                return None
            salt = secrets.token_hex(16)
            profile["pin_salt"] = salt
            profile["pin_hash"] = _credential_hash(new_pin, salt)
            profile["last_recovered_at"] = now_iso()
            profile["signature"] = _profile_signature(profile)
            profiles[index] = profile
            _save_profiles_unlocked(profiles)
            return profile
    return None


def create_session(chatbot_id: str) -> str:
    token = secrets.token_urlsafe(32)
    with SESSIONS_LOCK:
        SESSIONS[token] = {"expiry": time.time() + SESSION_TTL_SECONDS, "chatbot_id": normalize_chatbot_id(chatbot_id)}
    return token


def session_is_valid(token: str) -> bool:
    if not token:
        return False
    now = time.time()
    with SESSIONS_LOCK:
        expired = [key for key, item in SESSIONS.items() if float(item.get("expiry", 0)) < now]
        for key in expired:
            SESSIONS.pop(key, None)
        item = SESSIONS.get(token)
        if not item or float(item.get("expiry", 0)) < now:
            SESSIONS.pop(token, None)
            return False
        item["expiry"] = now + SESSION_TTL_SECONDS
        return True


def session_chatbot_id(token: str) -> str:
    if not session_is_valid(token):
        return ""
    with SESSIONS_LOCK:
        return str(SESSIONS.get(token, {}).get("chatbot_id", ""))


def load_file_index() -> list[dict[str, Any]]:
    data = read_json_file(INDEX_PATH, [])
    if not isinstance(data, list):
        return []
    cleaned = []
    for item in data:
        if not isinstance(item, dict):
            continue
        stored = str(item.get("stored_name", ""))
        path = STORAGE_DIR / stored
        if path.is_file():
            item["size"] = path.stat().st_size
            cleaned.append(item)
    return cleaned


def save_file_index(items: list[dict[str, Any]]) -> None:
    atomic_write_json(INDEX_PATH, items)


def storage_used_bytes() -> int:
    total = 0
    for path in STORAGE_DIR.iterdir():
        if path.is_file():
            try:
                total += path.stat().st_size
            except OSError:
                pass
    return total


def storage_payload() -> dict[str, Any]:
    items = load_file_index()
    used_bytes = storage_used_bytes()
    return {
        "files": sorted(items, key=lambda item: item.get("uploaded_at", ""), reverse=True),
        "used_bytes": used_bytes,
        "max_bytes": MAX_STORAGE_BYTES,
        "warning_bytes": STORAGE_WARNING_BYTES,
        "warning_active": used_bytes > STORAGE_WARNING_BYTES,
        "batch_max_bytes": MAX_UPLOAD_BATCH_BYTES,
        "batch_max_files": MAX_UPLOAD_FILES,
    }


def safe_filename(name: str) -> str:
    base = Path(name).name
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    if not stem:
        stem = "document.pdf"
    if not stem.lower().endswith(".pdf"):
        stem += ".pdf"
    return stem[:160]


def find_file_by_id(file_id: str) -> tuple[dict[str, Any], Path] | None:
    for item in load_file_index():
        if str(item.get("id")) == file_id:
            path = STORAGE_DIR / str(item.get("stored_name", ""))
            if path.is_file():
                return item, path
    return None


def extract_pdf_text(paths: list[Path], max_chars: int = PDF_TEXT_MAX_CHARS) -> tuple[str, list[str]]:
    warnings: list[str] = []
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        return "", ["Local PDF reading needs the pypdf package. Run the start script again to install requirements."]

    chunks: list[str] = []
    remaining = max_chars
    for path in paths:
        try:
            reader = PdfReader(str(path))
            file_chunks = [f"\n--- PDF: {path.name} ---\n"]
            for page_number, page in enumerate(reader.pages, start=1):
                if remaining <= 0:
                    break
                text = page.extract_text() or ""
                if text.strip():
                    snippet = text[:remaining]
                    file_chunks.append(f"\n[Page {page_number}]\n{snippet}")
                    remaining -= len(snippet)
            joined = "".join(file_chunks)
            if len(joined.strip()) <= len(f"--- PDF: {path.name} ---") + 3:
                warnings.append(f"{path.name} appears scanned or has no extractable selectable text. This free local build does not include OCR.")
            else:
                chunks.append(joined)
        except Exception as exc:
            warnings.append(f"Could not read {path.name} locally: {exc}")
    return "\n".join(chunks), warnings


# ---------------- Local symbolic tutor ----------------

def import_sympy() -> tuple[Any, Any, Any, Any] | None:
    try:
        import sympy as sp  # type: ignore
        from sympy.parsing.sympy_parser import (  # type: ignore
            convert_xor,
            implicit_multiplication_application,
            parse_expr,
            standard_transformations,
        )
        transformations = standard_transformations + (implicit_multiplication_application, convert_xor)
        return sp, parse_expr, transformations, standard_transformations
    except ImportError:
        return None


def clean_math_text(text: str) -> str:
    replacements = {
        "−": "-", "×": "*", "÷": "/", "²": "^2", "³": "^3",
        "π": "pi", "√": "sqrt", "“": '"', "”": '"',
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text.strip()


def safe_sympy_parse(expression: str, symbols: dict[str, Any], sp: Any, parse_expr: Any, transformations: Any) -> Any:
    expression = clean_math_text(expression)
    if len(expression) > 500:
        raise ValueError("Expression is too long for local symbolic mode.")
    if not re.fullmatch(r"[A-Za-z0-9_+\-*/^().,=\s]+", expression):
        raise ValueError("Expression contains unsupported characters.")
    banned = ("__", "import", "lambda", "eval", "exec", "open", "os.", "sys.", "subprocess")
    lowered = expression.lower()
    if any(word in lowered for word in banned):
        raise ValueError("Expression contains a blocked keyword.")
    local_dict = {
        **symbols,
        "sin": sp.sin, "cos": sp.cos, "tan": sp.tan,
        "asin": sp.asin, "acos": sp.acos, "atan": sp.atan,
        "sqrt": sp.sqrt, "log": sp.log, "ln": sp.log,
        "exp": sp.exp, "pi": sp.pi, "e": sp.E,
    }
    global_dict = {
        "__builtins__": {},
        "Symbol": sp.Symbol,
        "Integer": sp.Integer,
        "Float": sp.Float,
        "Rational": sp.Rational,
        "Function": sp.Function,
        "Pow": sp.Pow,
        "Add": sp.Add,
        "Mul": sp.Mul,
    }
    return parse_expr(expression, local_dict=local_dict, global_dict=global_dict, transformations=transformations, evaluate=True)


def extract_expression_after(text: str, keywords: tuple[str, ...]) -> str:
    lowered = text.lower()
    position = -1
    matched = ""
    for keyword in keywords:
        found = lowered.find(keyword)
        if found >= 0 and (position < 0 or found < position):
            position = found
            matched = keyword
    if position < 0:
        return text.strip()
    expression = text[position + len(matched):].strip(" :?.\n")
    expression = re.split(r"\b(?:show|explain|step by step|with respect to)\b", expression, flags=re.I)[0].strip()
    return expression


def format_sympy_answer(title: str, concept: str, working: list[str], answer: str, check: str) -> str:
    return (
        f"1. What the question is asking\n{title}\n\n"
        f"2. Key concept\n{concept}\n\n"
        "3. Step-by-step working\n" + "\n".join(f"• {line}" for line in working) + "\n\n"
        f"4. Final answer\n{answer}\n\n"
        f"5. Quick check\n{check}"
    )


def local_symbolic_solver(question: str) -> str | None:
    imported = import_sympy()
    if not imported:
        return None
    sp, parse_expr, transformations, _ = imported
    q = clean_math_text(question)
    lower = q.lower()
    symbol_names = sorted(set(re.findall(r"\b[a-zA-Z]\b", q)) | {"x", "y", "t"})
    symbols = {name: sp.Symbol(name, real=True) for name in symbol_names}

    try:
        # Differentiate
        if any(word in lower for word in ("differentiate", "derivative", "dy/dx", "d/dx")):
            expression = extract_expression_after(q, ("differentiate", "derivative of", "derivative"))
            expression = re.sub(r"^(?:y|f\(x\))\s*=\s*", "", expression, flags=re.I)
            variable_match = re.search(r"with respect to\s+([a-zA-Z])", q, flags=re.I)
            variable = symbols.get(variable_match.group(1), symbols["x"]) if variable_match else symbols["x"]
            expr = safe_sympy_parse(expression, symbols, sp, parse_expr, transformations)
            result = sp.diff(expr, variable)
            working = [
                f"Write the function as {sp.sstr(expr)}.",
                f"Differentiate each term with respect to {variable}.",
                f"Simplify the derivative to {sp.sstr(result)}.",
            ]
            return format_sympy_answer(
                "Find the rate of change of the function.",
                "Use differentiation rules such as the power, product, quotient, and chain rules.",
                working,
                f"d/d{variable} = {sp.sstr(result)}",
                f"Differentiating or simplifying the original expression gives the same result: {sp.sstr(sp.simplify(result))}.",
            )

        # Integrate
        if any(word in lower for word in ("integrate", "integral", "∫")):
            expression = extract_expression_after(q, ("integrate", "integral of", "integral"))
            expression = expression.replace("∫", "")
            expression = re.sub(r"\s*d[a-zA-Z]\s*$", "", expression)
            variable_match = re.search(r"d([a-zA-Z])\b", q)
            variable = symbols.get(variable_match.group(1), symbols["x"]) if variable_match else symbols["x"]
            bounds = re.search(r"from\s+([^\s]+)\s+to\s+([^\s]+)", q, flags=re.I)
            if bounds:
                expression = re.split(r"\bfrom\b", expression, maxsplit=1, flags=re.I)[0].strip()
            expr = safe_sympy_parse(expression, symbols, sp, parse_expr, transformations)
            if bounds:
                a = safe_sympy_parse(bounds.group(1), symbols, sp, parse_expr, transformations)
                b = safe_sympy_parse(bounds.group(2), symbols, sp, parse_expr, transformations)
                result = sp.integrate(expr, (variable, a, b))
                answer = f"∫ from {a} to {b} = {sp.sstr(result)}"
                check = "A definite integral is checked by evaluating an antiderivative at the upper and lower limits."
            else:
                result = sp.integrate(expr, variable)
                answer = f"{sp.sstr(result)} + C"
                check = f"Differentiate {sp.sstr(result)} to recover {sp.sstr(sp.diff(result, variable))}."
            return format_sympy_answer(
                "Find an antiderivative or signed area.",
                "Integration reverses differentiation; an indefinite integral includes a constant C.",
                [f"Integrand: {sp.sstr(expr)}.", f"Integrate with respect to {variable}.", f"Simplify to {sp.sstr(result)}."],
                answer,
                check,
            )

        # Factor / expand / simplify
        for keyword, operation, concept in (
            ("factor", sp.factor, "Rewrite the expression as a product of simpler factors."),
            ("expand", sp.expand, "Multiply out brackets and collect terms."),
            ("simplify", sp.simplify, "Apply algebraic identities and cancel common factors."),
        ):
            if keyword in lower:
                expression = extract_expression_after(q, (keyword,))
                expr = safe_sympy_parse(expression, symbols, sp, parse_expr, transformations)
                result = operation(expr)
                return format_sympy_answer(
                    f"{keyword.capitalize()} the given expression.", concept,
                    [f"Start with {sp.sstr(expr)}.", f"Apply the {keyword} operation.", f"The result is {sp.sstr(result)}."],
                    sp.sstr(result),
                    f"Expanding or simplifying the result returns an equivalent expression: {sp.sstr(sp.simplify(result - expr))} = 0.",
                )

        # Solve equations or simultaneous equations
        if "solve" in lower or re.search(r"\bfind\s+[a-zA-Z]\b", lower):
            after = extract_expression_after(q, ("solve",))
            after = re.sub(r"\bfor\s+[a-zA-Z](?:\s*,\s*[a-zA-Z])*\s*$", "", after, flags=re.I)
            equation_parts = [part.strip() for part in re.split(r"[;\n]+", after) if "=" in part]
            if not equation_parts and "=" in after:
                # Split comma-separated simultaneous equations only when each piece has '='.
                comma_parts = [part.strip() for part in after.split(",")]
                equation_parts = comma_parts if sum("=" in p for p in comma_parts) >= 1 else [after]
            if equation_parts:
                equations = []
                used_symbols: set[Any] = set()
                for part in equation_parts[:6]:
                    left_text, right_text = part.split("=", 1)
                    left = safe_sympy_parse(left_text, symbols, sp, parse_expr, transformations)
                    right = safe_sympy_parse(right_text, symbols, sp, parse_expr, transformations)
                    equation = sp.Eq(left, right)
                    equations.append(equation)
                    used_symbols.update(equation.free_symbols)
                requested_match = re.search(r"\bfor\s+([a-zA-Z](?:\s*,\s*[a-zA-Z])*)", q, flags=re.I)
                requested = re.findall(r"[a-zA-Z]", requested_match.group(1)) if requested_match else []
                variables = [symbols[name] for name in requested if name in symbols] or sorted(used_symbols, key=lambda s: s.name)
                if not variables:
                    variables = [symbols["x"]]
                result = sp.solve(equations, variables, dict=len(variables) > 1)
                if len(variables) == 1 and isinstance(result, dict):
                    final_result = f"{variables[0]} = {sp.sstr(result.get(variables[0]))}"
                elif len(variables) == 1 and isinstance(result, list):
                    flattened = [value[0] if isinstance(value, (tuple, list)) and len(value) == 1 else value for value in result]
                    final_result = ", ".join(f"{variables[0]} = {sp.sstr(value)}" for value in flattened)
                elif isinstance(result, list) and result and isinstance(result[0], dict):
                    final_result = "; ".join(", ".join(f"{var} = {sp.sstr(value)}" for var, value in solution.items()) for solution in result)
                else:
                    final_result = sp.sstr(result)
                working = [f"Convert the statement to {sp.sstr(eq)}." for eq in equations]
                working.append(f"Solve for {', '.join(str(v) for v in variables)}.")
                working.append(f"Solutions found: {final_result}.")
                return format_sympy_answer(
                    "Find the value or values that make the equation(s) true.",
                    "Perform the same valid algebraic operation on both sides, or solve the simultaneous system.",
                    working,
                    final_result,
                    "Substitute each solution into the original equation(s); both sides should match.",
                )

        # Bare calculation
        calc_match = re.search(r"(?:calculate|evaluate|work out)\s+(.+)", q, flags=re.I)
        if calc_match:
            expression = calc_match.group(1).strip(" ?.\n")
            expr = safe_sympy_parse(expression, symbols, sp, parse_expr, transformations)
            result = sp.N(expr) if not expr.free_symbols else sp.simplify(expr)
            return format_sympy_answer(
                "Evaluate the expression.",
                "Use the order of operations and preserve exact values until the final line.",
                [f"Expression: {sp.sstr(expr)}.", f"Evaluate or simplify it to {sp.sstr(result)}."],
                sp.sstr(result),
                "Estimate the size and sign to check that the result is reasonable.",
            )
    except Exception:
        return None
    return None


PHYSICS_FORMULAS = [
    {
        "name": "Hooke's law",
        "keywords": ("spring", "extension", "compression", "elastic", "spring constant", "hooke"),
        "strong_keywords": ("spring", "spring constant", "hooke", "extension", "compression"),
        "formula": "F = k * x",
        "variables": {
            "F": ("spring force", "elastic force", "force"),
            "k": ("spring constant", "force constant"),
            "x": ("extension", "compression", "change in length"),
        },
        "quantities": {"F": "force", "k": "spring_constant", "x": "length"},
        "units": {"F": "N", "k": "N/m", "x": "m"},
        "priority": 30,
    },
    {
        "name": "centripetal force",
        "keywords": ("centripetal", "circular", "circle", "radius", "angular"),
        "strong_keywords": ("centripetal", "circular motion", "moves in a circle", "radius"),
        "formula": "F = m * v^2 / r",
        "variables": {
            "F": ("centripetal force", "radial force", "force"),
            "m": ("mass",),
            "v": ("speed", "velocity"),
            "r": ("radius",),
        },
        "quantities": {"F": "force", "m": "mass", "v": "speed", "r": "length"},
        "units": {"F": "N", "m": "kg", "v": "m/s", "r": "m"},
        "priority": 28,
    },
    {
        "name": "Newton's second law",
        "keywords": ("resultant force", "net force", "force", "mass", "acceleration"),
        "strong_keywords": ("resultant force", "net force", "accelerates", "acceleration"),
        "exclude_keywords": ("spring", "hooke", "centripetal", "circular", "radius"),
        "formula": "F = m * a",
        "variables": {"F": ("resultant force", "net force", "force"), "m": ("mass",), "a": ("acceleration",)},
        "quantities": {"F": "force", "m": "mass", "a": "acceleration"},
        "units": {"F": "N", "m": "kg", "a": "m/s^2"},
        "priority": 20,
    },
    {
        "name": "weight",
        "keywords": ("weight", "mass", "gravitational field strength", "gravity"),
        "strong_keywords": ("weight", "gravitational field strength"),
        "formula": "W = m * g",
        "variables": {"W": ("weight",), "m": ("mass",), "g": ("gravity", "gravitational field strength")},
        "quantities": {"W": "force", "m": "mass", "g": "acceleration"},
        "units": {"W": "N", "m": "kg", "g": "N/kg"},
        "defaults": {"g": 9.81},
        "priority": 18,
    },
    {
        "name": "speed",
        "keywords": ("speed", "distance", "time"),
        "strong_keywords": ("average speed", "speed"),
        "formula": "v = s / t",
        "variables": {"s": ("distance", "displacement"), "t": ("time",), "v": ("speed", "velocity")},
        "quantities": {"s": "length", "t": "time", "v": "speed"},
        "units": {"s": "m", "t": "s", "v": "m/s"},
        "priority": 8,
    },
    {
        "name": "acceleration",
        "keywords": ("acceleration", "initial velocity", "final velocity", "time"),
        "strong_keywords": ("initial velocity", "final velocity", "accelerates from"),
        "formula": "a = (v - u) / t",
        "variables": {"u": ("initial velocity", "initial speed"), "v": ("final velocity", "final speed"), "t": ("time",), "a": ("acceleration",)},
        "quantities": {"u": "speed", "v": "speed", "t": "time", "a": "acceleration"},
        "units": {"u": "m/s", "v": "m/s", "t": "s", "a": "m/s^2"},
        "priority": 10,
    },
    {
        "name": "uniform acceleration",
        "keywords": ("initial velocity", "final velocity", "acceleration", "distance", "displacement"),
        "strong_keywords": ("v^2", "u^2", "stopping distance"),
        "formula": "v^2 = u^2 + 2 * a * s",
        "variables": {"u": ("initial velocity", "initial speed"), "v": ("final velocity", "final speed"), "a": ("acceleration",), "s": ("distance", "displacement")},
        "quantities": {"u": "speed", "v": "speed", "a": "acceleration", "s": "length"},
        "units": {"u": "m/s", "v": "m/s", "a": "m/s^2", "s": "m"},
        "priority": 9,
    },
    {
        "name": "momentum",
        "keywords": ("momentum", "mass", "velocity"),
        "strong_keywords": ("momentum",),
        "formula": "p = m * v",
        "variables": {"p": ("momentum",), "m": ("mass",), "v": ("velocity", "speed")},
        "quantities": {"p": "momentum", "m": "mass", "v": "speed"},
        "units": {"p": "kg m/s", "m": "kg", "v": "m/s"},
        "priority": 12,
    },
    {
        "name": "impulse",
        "keywords": ("impulse", "change in momentum", "force", "time"),
        "strong_keywords": ("impulse", "change in momentum"),
        "formula": "J = F * t",
        "variables": {"J": ("impulse", "change in momentum"), "F": ("force",), "t": ("time", "contact time")},
        "quantities": {"J": "momentum", "F": "force", "t": "time"},
        "units": {"J": "N s", "F": "N", "t": "s"},
        "priority": 15,
    },
    {
        "name": "kinetic energy",
        "keywords": ("kinetic energy", "mass", "speed"),
        "strong_keywords": ("kinetic energy",),
        "formula": "E = m * v^2 / 2",
        "variables": {"E": ("kinetic energy",), "m": ("mass",), "v": ("speed", "velocity")},
        "quantities": {"E": "energy", "m": "mass", "v": "speed"},
        "units": {"E": "J", "m": "kg", "v": "m/s"},
        "priority": 15,
    },
    {
        "name": "gravitational potential energy",
        "keywords": ("gravitational potential energy", "potential energy", "height", "mass"),
        "strong_keywords": ("gravitational potential energy", "gpe"),
        "formula": "E = m * g * h",
        "variables": {"E": ("gravitational potential energy", "potential energy", "gpe"), "m": ("mass",), "g": ("gravity", "gravitational field strength"), "h": ("height", "vertical height")},
        "quantities": {"E": "energy", "m": "mass", "g": "acceleration", "h": "length"},
        "units": {"E": "J", "m": "kg", "g": "N/kg", "h": "m"},
        "defaults": {"g": 9.81},
        "priority": 14,
    },
    {
        "name": "work done",
        "keywords": ("work done", "force", "distance"),
        "strong_keywords": ("work done", "work"),
        "formula": "E = F * s",
        "variables": {"E": ("work done", "work", "energy transferred"), "F": ("force",), "s": ("distance", "distance moved")},
        "quantities": {"E": "energy", "F": "force", "s": "length"},
        "units": {"E": "J", "F": "N", "s": "m"},
        "priority": 12,
    },
    {
        "name": "power",
        "keywords": ("power", "energy", "work", "time"),
        "strong_keywords": ("power",),
        "formula": "P = E / t",
        "variables": {"P": ("power",), "E": ("energy", "work done", "energy transferred"), "t": ("time",)},
        "quantities": {"P": "power", "E": "energy", "t": "time"},
        "units": {"P": "W", "E": "J", "t": "s"},
        "priority": 10,
    },
    {
        "name": "density",
        "keywords": ("density", "mass", "volume"),
        "strong_keywords": ("density",),
        "formula": "rho = m / V",
        "variables": {"rho": ("density",), "m": ("mass",), "V": ("volume",)},
        "quantities": {"rho": "density", "m": "mass", "V": "volume"},
        "units": {"rho": "kg/m^3", "m": "kg", "V": "m^3"},
        "priority": 12,
    },
    {
        "name": "pressure",
        "keywords": ("pressure", "force", "area"),
        "strong_keywords": ("pressure",),
        "formula": "P = F / A",
        "variables": {"P": ("pressure",), "F": ("force",), "A": ("area",)},
        "quantities": {"P": "pressure", "F": "force", "A": "area"},
        "units": {"P": "Pa", "F": "N", "A": "m^2"},
        "priority": 12,
    },
    {
        "name": "liquid pressure",
        "keywords": ("liquid pressure", "depth", "density", "gravitational field strength"),
        "strong_keywords": ("liquid pressure", "depth", "hydrostatic"),
        "formula": "P = rho * g * h",
        "variables": {"P": ("pressure", "liquid pressure"), "rho": ("density", "liquid density"), "g": ("gravity", "gravitational field strength"), "h": ("depth", "height")},
        "quantities": {"P": "pressure", "rho": "density", "g": "acceleration", "h": "length"},
        "units": {"P": "Pa", "rho": "kg/m^3", "g": "N/kg", "h": "m"},
        "defaults": {"g": 9.81},
        "priority": 16,
    },
    {
        "name": "Ohm's law",
        "keywords": ("voltage", "potential difference", "current", "resistance", "ohm"),
        "strong_keywords": ("ohm", "resistance"),
        "formula": "V = I * R",
        "variables": {"V": ("voltage", "potential difference"), "I": ("current",), "R": ("resistance",)},
        "quantities": {"V": "voltage", "I": "current", "R": "resistance"},
        "units": {"V": "V", "I": "A", "R": "ohm"},
        "priority": 15,
    },
    {
        "name": "electrical power",
        "keywords": ("electrical power", "power", "voltage", "current"),
        "strong_keywords": ("electrical power",),
        "formula": "P = V * I",
        "variables": {"P": ("power", "electrical power"), "V": ("voltage", "potential difference"), "I": ("current",)},
        "quantities": {"P": "power", "V": "voltage", "I": "current"},
        "units": {"P": "W", "V": "V", "I": "A"},
        "priority": 11,
    },
    {
        "name": "electric charge",
        "keywords": ("charge", "current", "time"),
        "strong_keywords": ("charge",),
        "formula": "Q = I * t",
        "variables": {"Q": ("charge",), "I": ("current",), "t": ("time",)},
        "quantities": {"Q": "charge", "I": "current", "t": "time"},
        "units": {"Q": "C", "I": "A", "t": "s"},
        "priority": 12,
    },
    {
        "name": "wave speed",
        "keywords": ("wave", "frequency", "wavelength", "wave speed"),
        "strong_keywords": ("wavelength", "wave speed"),
        "formula": "v = f * lam",
        "variables": {"v": ("wave speed", "speed"), "f": ("frequency",), "lam": ("wavelength",)},
        "quantities": {"v": "speed", "f": "frequency", "lam": "length"},
        "units": {"v": "m/s", "f": "Hz", "lam": "m"},
        "priority": 15,
    },
]


NUMBER_RE = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"

PHYSICS_UNIT_PATTERNS: dict[str, tuple[tuple[str, float], ...]] = {
    "spring_constant": ((r"N\s*/\s*m\b", 1.0), (r"N\s*cm\s*\^?\s*-?1\b", 100.0), (r"N\s*/\s*cm\b", 100.0)),
    "acceleration": ((r"m\s*/\s*s\s*\^\s*2\b", 1.0), (r"m\s*s\s*\^\s*-2\b", 1.0), (r"N\s*/\s*kg\b", 1.0), (r"cm\s*/\s*s\s*\^\s*2\b", 0.01)),
    "speed": ((r"km\s*/\s*h\b", 1.0 / 3.6), (r"m\s*/\s*s(?!\s*\^\s*2)\b", 1.0), (r"cm\s*/\s*s\b", 0.01)),
    "momentum": ((r"kg\s*[·* ]\s*m\s*/\s*s\b", 1.0), (r"N\s*s\b", 1.0)),
    "density": ((r"kg\s*/\s*m\s*\^\s*3\b", 1.0), (r"g\s*/\s*cm\s*\^\s*3\b", 1000.0)),
    "pressure": ((r"MPa\b", 1_000_000.0), (r"kPa\b", 1000.0), (r"Pa\b", 1.0)),
    "area": ((r"m\s*\^\s*2\b", 1.0), (r"cm\s*\^\s*2\b", 1e-4), (r"mm\s*\^\s*2\b", 1e-6)),
    "volume": ((r"m\s*\^\s*3\b", 1.0), (r"dm\s*\^\s*3\b", 1e-3), (r"cm\s*\^\s*3\b", 1e-6), (r"(?:litre|liter|L)\b", 1e-3)),
    "mass": ((r"kg\b", 1.0), (r"g\b", 0.001), (r"mg\b", 1e-6)),
    "force": ((r"kN\b", 1000.0), (r"N\b(?!\s*/)", 1.0)),
    "energy": ((r"MJ\b", 1_000_000.0), (r"kJ\b", 1000.0), (r"J\b", 1.0)),
    "power": ((r"MW\b", 1_000_000.0), (r"kW\b", 1000.0), (r"W\b", 1.0)),
    "time": ((r"ms\b", 0.001), (r"(?:seconds?|secs?|s)\b", 1.0), (r"(?:minutes?|mins?|min)\b", 60.0), (r"(?:hours?|hrs?|h)\b", 3600.0)),
    "length": ((r"km\b", 1000.0), (r"cm\b", 0.01), (r"mm\b", 0.001), (r"m\b(?!\s*/|\s*\^)", 1.0)),
    "voltage": ((r"kV\b", 1000.0), (r"mV\b", 0.001), (r"V\b", 1.0)),
    "current": ((r"mA\b", 0.001), (r"A\b", 1.0)),
    "resistance": ((r"k(?:ohm|Ω)\b", 1000.0), (r"(?:ohms?|Ω)\b", 1.0)),
    "charge": ((r"mC\b", 0.001), (r"C\b", 1.0)),
    "frequency": ((r"MHz\b", 1_000_000.0), (r"kHz\b", 1000.0), (r"Hz\b", 1.0)),
}


def _normalise_physics_text(question: str) -> str:
    return clean_math_text(question).replace("⁻", "-").replace("·", "*")


def _unit_candidates(text: str, quantity: str) -> list[tuple[float, int, int, str]]:
    matches: list[tuple[float, int, int, str]] = []
    for unit_pattern, factor in PHYSICS_UNIT_PATTERNS.get(quantity, ()):
        pattern = rf"(?<![A-Za-z0-9.])({NUMBER_RE})\s*({unit_pattern})"
        for match in re.finditer(pattern, text, flags=re.I):
            try:
                value = float(match.group(1)) * factor
            except ValueError:
                continue
            matches.append((value, match.start(), match.end(), match.group(0)))
    # Keep the longest unit match at a given numeric position.
    unique: dict[int, tuple[float, int, int, str]] = {}
    for item in sorted(matches, key=lambda value: (value[1], -(value[2] - value[1]))):
        unique.setdefault(item[1], item)
    return list(unique.values())


def _explicit_alias_value(text: str, aliases: tuple[str, ...], quantity: str) -> float | None:
    unit_patterns = PHYSICS_UNIT_PATTERNS.get(quantity, ())
    unit_union = "|".join(f"(?:{pattern})" for pattern, _factor in unit_patterns)
    factors = [(re.compile(rf"^(?:{pattern})$", flags=re.I), factor) for pattern, factor in unit_patterns]
    for alias in sorted(aliases, key=len, reverse=True):
        patterns = [
            rf"\b{re.escape(alias)}\b\s*(?:is|=|of|at|by)?\s*({NUMBER_RE})\s*({unit_union})?",
            rf"({NUMBER_RE})\s*({unit_union})?\s*(?:of\s+)?\b{re.escape(alias)}\b",
        ]
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.I)
            if not match:
                continue
            value = float(match.group(1))
            unit = (match.group(2) or "").strip()
            if unit:
                for compiled, factor in factors:
                    if compiled.match(unit):
                        value *= factor
                        break
            return value
    return None


def parse_named_values(question: str, formula: dict[str, Any]) -> dict[str, float]:
    values: dict[str, float] = {}
    text = _normalise_physics_text(question)
    variables: dict[str, tuple[str, ...]] = formula["variables"]
    quantities: dict[str, str] = formula.get("quantities", {})

    # Explicit aliases are strongest: "mass of 4 kg", "initial speed = 2 m/s".
    for variable, aliases in variables.items():
        quantity = quantities.get(variable, "")
        value = _explicit_alias_value(text, aliases, quantity)
        if value is not None:
            values[variable] = value

    # Single-letter assignments such as m=2 kg or r = 0.5 m.
    for variable in variables:
        quantity = quantities.get(variable, "")
        unit_patterns = PHYSICS_UNIT_PATTERNS.get(quantity, ())
        unit_union = "|".join(f"(?:{pattern})" for pattern, _factor in unit_patterns)
        match = re.search(rf"(?<![A-Za-z]){re.escape(variable)}\s*=\s*({NUMBER_RE})\s*({unit_union})?", text, flags=re.I)
        if match:
            value = float(match.group(1))
            unit = (match.group(2) or "").strip()
            for pattern, factor in unit_patterns:
                if unit and re.fullmatch(pattern, unit, flags=re.I):
                    value *= factor
                    break
            values[variable] = value

    # Unit-driven inference handles natural exam wording such as
    # "A 4 kg object accelerates at 3 m/s^2" even when the word "mass" is absent.
    for variable, aliases in variables.items():
        if variable in values:
            continue
        quantity = quantities.get(variable, "")
        candidates = _unit_candidates(text, quantity)
        if not candidates:
            continue
        ranked: list[tuple[int, float]] = []
        for value, start, end, _raw in candidates:
            context = text[max(0, start - 55): min(len(text), end + 55)].lower()
            score = max((8 if alias.lower() in context else 0 for alias in aliases), default=0)
            if variable == "u" and any(word in context for word in ("initial", "from", "starts at")):
                score += 6
            if variable == "v" and any(word in context for word in ("final", "to", "reaches")):
                score += 6
            if variable in {"r", "h", "x"} and any(alias.lower() in context for alias in aliases):
                score += 5
            ranked.append((score, value))
        ranked.sort(key=lambda item: item[0], reverse=True)
        if len(ranked) == 1 or ranked[0][0] > ranked[1][0]:
            values[variable] = ranked[0][1]
        elif len(candidates) == 1:
            values[variable] = candidates[0][0]

    return values


def _requested_physics_variable(question: str, formula: dict[str, Any]) -> str | None:
    target_text = ""
    match = re.search(r"(?:find|calculate|determine|work out|what is)\s+(?:the\s+)?(.+?)(?:\.|,|\?|\s+when\b|\s+if\b|$)", question, flags=re.I)
    if match:
        target_text = match.group(1).lower().strip()
    for variable, aliases in formula["variables"].items():
        if target_text == variable.lower() or any(re.search(rf"\b{re.escape(alias.lower())}\b", target_text) for alias in aliases):
            return variable
    return None


def _physics_formula_score(question: str, formula: dict[str, Any]) -> int:
    lower = _normalise_physics_text(question).lower()
    if any(term in lower for term in formula.get("exclude_keywords", ())):
        return -10_000
    score = int(formula.get("priority", 0))
    score += 3 * sum(1 for keyword in formula.get("keywords", ()) if keyword in lower)
    score += 12 * sum(1 for keyword in formula.get("strong_keywords", ()) if keyword in lower)
    values = parse_named_values(question, formula)
    score += 4 * len(values)
    if _requested_physics_variable(question, formula):
        score += 8
    return score


def local_physics_solver(question: str) -> str | None:
    imported = import_sympy()
    if not imported:
        return None
    sp, parse_expr, transformations, _ = imported
    ranked = sorted(((_physics_formula_score(question, formula), formula) for formula in PHYSICS_FORMULAS), key=lambda item: item[0], reverse=True)
    if not ranked or ranked[0][0] <= 0:
        return None

    for _score, formula in ranked[:4]:
        if _score <= 0:
            continue
        symbols = {name: sp.Symbol(name, real=True) for name in formula["variables"]}
        values = parse_named_values(question, formula)
        values.update({key: value for key, value in formula.get("defaults", {}).items() if key not in values})
        requested = _requested_physics_variable(question, formula)
        missing = [name for name in formula["variables"] if name not in values]
        if requested is None and len(missing) == 1:
            requested = missing[0]
        if requested is None or requested in values:
            continue
        try:
            left_text, right_text = formula["formula"].split("=", 1)
            equation = sp.Eq(
                safe_sympy_parse(left_text, symbols, sp, parse_expr, transformations),
                safe_sympy_parse(right_text, symbols, sp, parse_expr, transformations),
            )
            substituted = equation.subs({symbols[name]: value for name, value in values.items()})
            solutions = sp.solve(substituted, symbols[requested])
            if not solutions:
                continue
            solution = sp.simplify(solutions[0])
            if getattr(solution, "free_symbols", set()):
                continue
            numeric = sp.N(solution, 7)
            if numeric.has(sp.zoo, sp.oo, -sp.oo, sp.nan) or numeric.is_real is False:
                continue
            known_lines = [f"{name} = {value:g} {formula['units'].get(name, '')}".strip() for name, value in values.items()]
            unit = formula["units"].get(requested, "")
            return format_sympy_answer(
                f"Use the supplied quantities to find {requested}.",
                f"Use the {formula['name']} relationship: {formula['formula']}.",
                [*known_lines, f"Substitute into {formula['formula']} to get {sp.sstr(substituted)}.", f"Rearrange for {requested}: {requested} = {sp.sstr(numeric)}."],
                f"{requested} = {sp.sstr(numeric)} {unit}".strip(),
                "Check the units and substitute the answer back into the original formula.",
            )
        except Exception:
            continue
    return None


# ---------------- Local chemistry tutor ----------------


def load_periodic_data() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    raw = read_json_file(ROOT / "periodic_table.json", [])
    by_symbol: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol", "")).strip()
            name = str(item.get("name", "")).strip()
            if symbol:
                by_symbol[symbol] = item
            if name:
                by_name[name.lower()] = item
    return by_symbol, by_name


ELEMENTS_BY_SYMBOL, ELEMENTS_BY_NAME = load_periodic_data()


def merge_counts(target: dict[str, int], source: dict[str, int], multiplier: int = 1) -> None:
    for element, count in source.items():
        target[element] = target.get(element, 0) + count * multiplier


def strip_formula_annotations(formula: str) -> str:
    text = formula.strip().replace(" ", "").replace("·", ".")
    text = re.sub(r"\((?:aq|s|l|g)\)$", "", text, flags=re.I)
    text = re.sub(r"\^(?:\d+)?[+-]$", "", text)
    text = re.sub(r"[+-]$", "", text)
    return text


def parse_formula_part(formula: str, start: int = 0, stop: str | None = None) -> tuple[dict[str, int], int]:
    counts: dict[str, int] = {}
    index = start
    matching = {"(": ")", "[": "]", "{": "}"}
    while index < len(formula):
        char = formula[index]
        if stop and char == stop:
            return counts, index + 1
        if char in matching:
            inner, index = parse_formula_part(formula, index + 1, matching[char])
            number_match = re.match(r"\d+", formula[index:])
            multiplier = int(number_match.group(0)) if number_match else 1
            if number_match:
                index += len(number_match.group(0))
            merge_counts(counts, inner, multiplier)
            continue
        if char.isupper():
            symbol = char
            index += 1
            if index < len(formula) and formula[index].islower():
                symbol += formula[index]
                index += 1
            if symbol not in ELEMENTS_BY_SYMBOL:
                raise ValueError(f"Unknown element symbol: {symbol}")
            number_match = re.match(r"\d+", formula[index:])
            multiplier = int(number_match.group(0)) if number_match else 1
            if number_match:
                index += len(number_match.group(0))
            counts[symbol] = counts.get(symbol, 0) + multiplier
            continue
        if char.isdigit():
            raise ValueError(f"Unexpected number in formula near: {formula[index:]}")
        raise ValueError(f"Unsupported formula character: {char}")
    if stop:
        raise ValueError("Unclosed bracket in chemical formula.")
    return counts, index


def parse_formula(formula: str) -> dict[str, int]:
    clean = strip_formula_annotations(formula)
    if not clean:
        raise ValueError("Chemical formula is empty.")
    total: dict[str, int] = {}
    for hydrate_part in clean.split("."):
        if not hydrate_part:
            continue
        leading = re.match(r"^(\d+)(.+)$", hydrate_part)
        multiplier = int(leading.group(1)) if leading else 1
        body = leading.group(2) if leading else hydrate_part
        counts, end = parse_formula_part(body)
        if end != len(body):
            raise ValueError(f"Could not fully read formula: {formula}")
        merge_counts(total, counts, multiplier)
    if not total:
        raise ValueError(f"Could not read formula: {formula}")
    return total


def split_compounds(side: str) -> list[str]:
    # Molecular equations are supported. Ionic charge plus signs should be written with ^, e.g. Fe^3+.
    parts = [part.strip() for part in re.split(r"\s+\+\s+|(?<=[A-Za-z0-9)])\+(?=[A-Z(\[])", side) if part.strip()]
    return parts


def strip_leading_coefficient(compound: str) -> tuple[int, str]:
    match = re.match(r"^\s*(\d+)\s*(.+)$", compound)
    if match:
        return int(match.group(1)), match.group(2).strip()
    return 1, compound.strip()


def extract_equation(question: str) -> str | None:
    text = question.replace("⇌", "->").replace("→", "->").replace("⟶", "->")
    if "->" not in text and "=" not in text:
        return None
    # First isolate a conventional formula-only equation. This also handles Burmese text around it.
    formula = r"[A-Z][A-Za-z0-9()\[\]{}·.]*"
    side = rf"{formula}(?:\s*\+\s*{formula})*"
    match = re.search(rf"({side}\s*(?:->|=)\s*{side})", text)
    if match:
        return match.group(1).strip()
    text = re.sub(r"^.*?\b(?:balance|balanced|equation|reaction)\b\s*[:\-]?\s*", "", text, flags=re.I)
    text = re.split(r"\b(?:and explain|then explain|show the|with working|please explain)\b", text, maxsplit=1, flags=re.I)[0]
    text = text.strip().strip(".?!")
    return text if ("->" in text or "=" in text) else None


def lcm(a: int, b: int) -> int:
    return abs(a * b) // gcd(a, b) if a and b else 0


def balance_equation(equation: str) -> tuple[str, dict[str, tuple[int, int]]]:
    imported = import_sympy()
    if not imported:
        raise RuntimeError("Chemical equation balancing needs SymPy. Run the start script to install requirements.")
    sp, _parse_expr, _transformations, _standard = imported
    arrow = "->" if "->" in equation else "="
    left_text, right_text = equation.split(arrow, 1)
    left_raw = split_compounds(left_text)
    right_raw = split_compounds(right_text)
    if not left_raw or not right_raw:
        raise ValueError("Write an equation with reactants and products, for example Fe + O2 -> Fe2O3.")
    if len(left_raw) + len(right_raw) > 16:
        raise ValueError("This equation has too many compounds for the local balancer.")

    left = [strip_leading_coefficient(item)[1] for item in left_raw]
    right = [strip_leading_coefficient(item)[1] for item in right_raw]
    parsed = [parse_formula(item) for item in left + right]
    elements = sorted({element for counts in parsed for element in counts})
    matrix_rows = []
    for element in elements:
        matrix_rows.append([
            *[counts.get(element, 0) for counts in parsed[:len(left)]],
            *[-counts.get(element, 0) for counts in parsed[len(left):]],
        ])
    nullspace = sp.Matrix(matrix_rows).nullspace()
    if not nullspace:
        raise ValueError("No non-zero balancing solution was found. Check the formulas and products.")
    vector = nullspace[0]
    denominator_lcm = reduce(lcm, [int(value.q) for value in vector], 1)
    coefficients = [int(value * denominator_lcm) for value in vector]
    if all(value <= 0 for value in coefficients):
        coefficients = [-value for value in coefficients]
    if any(value == 0 for value in coefficients) or any(value < 0 for value in coefficients):
        raise ValueError("The equation needs additional compounds or a different reaction form.")
    coefficient_gcd = reduce(gcd, [abs(value) for value in coefficients])
    coefficients = [value // coefficient_gcd for value in coefficients]

    def render(items: list[str], coeffs: list[int]) -> str:
        return " + ".join(f"{'' if coefficient == 1 else coefficient}{formula}" for coefficient, formula in zip(coeffs, items))

    left_coeffs = coefficients[:len(left)]
    right_coeffs = coefficients[len(left):]
    atom_check: dict[str, tuple[int, int]] = {}
    for element in elements:
        left_count = sum(coefficient * counts.get(element, 0) for coefficient, counts in zip(left_coeffs, parsed[:len(left)]))
        right_count = sum(coefficient * counts.get(element, 0) for coefficient, counts in zip(right_coeffs, parsed[len(left):]))
        atom_check[element] = (left_count, right_count)
    return f"{render(left, left_coeffs)} → {render(right, right_coeffs)}", atom_check


def format_atom_check(atom_check: dict[str, tuple[int, int]]) -> str:
    return ", ".join(f"{element}: {left} = {right}" for element, (left, right) in atom_check.items())


def find_formula_candidate(question: str) -> str | None:
    cleaned = question.replace("₂", "2").replace("₃", "3").replace("₄", "4").replace("₅", "5").replace("₆", "6")
    candidates = re.findall(r"\b(?:[A-Z][a-z]?(?:\d+|\([^)]*\)\d*)?){1,12}\b", cleaned)
    ignored = {"A", "AS", "IGCSE", "Mr", "Ar", "Calculate", "Find"}
    valid: list[str] = []
    for candidate in candidates:
        if candidate in ignored:
            continue
        try:
            parse_formula(candidate)
            valid.append(candidate)
        except ValueError:
            pass
    return max(valid, key=len) if valid else None


def molar_mass_answer(formula: str) -> str:
    counts = parse_formula(formula)
    contributions: list[tuple[str, int, float, float]] = []
    total = 0.0
    for symbol, count in counts.items():
        mass = float(ELEMENTS_BY_SYMBOL[symbol].get("atomic_mass", 0.0))
        subtotal = count * mass
        contributions.append((symbol, count, mass, subtotal))
        total += subtotal
    working = [f"{symbol}: {count} × {mass:g} = {subtotal:.4g}" for symbol, count, mass, subtotal in contributions]
    expression = " + ".join(f"{count}({mass:g})" if count != 1 else f"{mass:g}" for _symbol, count, mass, _subtotal in contributions)
    return format_sympy_answer(
        f"Calculate the molar mass of {formula}.",
        "Add the relative atomic masses of every atom in the formula.",
        [f"Atom-count expression: {expression}.", *working, f"Total = {total:.5g}."],
        f"M({formula}) = {total:.5g} g mol⁻¹",
        "Recount the subscripts and make sure bracket multipliers apply to every atom inside the bracket.",
    )


def parse_scientific_number(text: str) -> float | None:
    cleaned = clean_math_text(text).replace("×", "x")
    cleaned = re.sub(r"(\d(?:\.\d+)?)\s*[xX*]\s*10\s*\^?\s*([+-]?\d+)", r"\1e\2", cleaned)
    match = re.search(r"-?\d+(?:\.\d+)?(?:e[+-]?\d+)?", cleaned, flags=re.I)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None



AVOGADRO_CONSTANT = 6.02214076e23
GAS_CONSTANT = 8.314462618


def _chem_number(text: str) -> float | None:
    return parse_scientific_number(text)


def _chem_match_value(text: str, patterns: tuple[tuple[str, float], ...]) -> float | None:
    clean = clean_math_text(text).replace("⁻", "-").replace("·", "*")
    for pattern, factor in patterns:
        match = re.search(rf"(?<![A-Za-z0-9.])({NUMBER_RE})\s*(?:{pattern})", clean, flags=re.I)
        if match:
            return float(match.group(1)) * factor
    return None


def _chem_alias_value(text: str, aliases: tuple[str, ...], units: tuple[tuple[str, float], ...] = ()) -> float | None:
    clean = clean_math_text(text).replace("⁻", "-").replace("·", "*")
    unit_union = "|".join(f"(?:{pattern})" for pattern, _factor in units)
    for alias in sorted(aliases, key=len, reverse=True):
        patterns = [
            rf"\b{re.escape(alias)}\b\s*(?:is|=|of|at)?\s*({NUMBER_RE})\s*({unit_union})?",
            rf"({NUMBER_RE})\s*({unit_union})?\s*(?:of\s+)?\b{re.escape(alias)}\b",
        ]
        for pattern in patterns:
            match = re.search(pattern, clean, flags=re.I)
            if not match:
                continue
            value = float(match.group(1))
            unit = (match.group(2) or "").strip()
            for unit_pattern, factor in units:
                if unit and re.fullmatch(unit_pattern, unit, flags=re.I):
                    value *= factor
                    break
            return value
    return None


def _formula_molar_mass(formula: str | None) -> float | None:
    if not formula:
        return None
    try:
        counts = parse_formula(formula)
    except ValueError:
        return None
    total = 0.0
    for symbol, count in counts.items():
        total += count * float(ELEMENTS_BY_SYMBOL[symbol].get("atomic_mass", 0.0))
    return total if total > 0 else None


def _chem_target(question: str) -> str:
    lower = question.lower()
    match = re.search(r"(?:find|calculate|determine|work out|what is)\s+(?:the\s+)?(.+?)(?:\.|,|\?|\s+when\b|\s+if\b|$)", lower)
    return match.group(1).strip() if match else lower


def chemistry_amounts_solver(question: str) -> str | None:
    lower = question.lower()
    target = _chem_target(question)
    formula = find_formula_candidate(question)

    molar_mass_units = ((r"g\s*mol\s*(?:\^?\s*-1|⁻¹)\b", 1.0), (r"kg\s*mol\s*(?:\^?\s*-1|⁻¹)\b", 1000.0))
    mass_units = ((r"kg\b", 1000.0), (r"mg\b", 0.001), (r"g\b(?!\s*mol)", 1.0))
    amount_units = ((r"mmol\b", 0.001), (r"mol\b(?!\s*(?:dm|m|cm|L|/))", 1.0))
    concentration_units = (
        (r"mol\s*dm\s*(?:\^?\s*-3|⁻³)\b", 1.0),
        (r"mol\s*/\s*(?:dm\s*(?:\^?\s*3|³)|L)\b", 1.0),
        (r"mmol\s*dm\s*(?:\^?\s*-3|⁻³)\b", 0.001),
    )
    volume_units = (
        (r"m\s*(?:\^?\s*3|³)\b", 1000.0),
        (r"dm\s*(?:\^?\s*3|³)\b", 1.0),
        (r"cm\s*(?:\^?\s*3|³)\b", 0.001),
        (r"mL\b", 0.001),
        (r"L\b", 1.0),
    )

    molar_mass = _chem_alias_value(question, ("molar mass", "relative formula mass", "mr"), molar_mass_units)
    if molar_mass is None:
        molar_mass = _chem_match_value(question, molar_mass_units)
    if molar_mass is None:
        molar_mass = _formula_molar_mass(formula)

    mass_g = _chem_alias_value(question, ("mass", "sample mass"), mass_units)
    if mass_g is None:
        mass_g = _chem_match_value(question, mass_units)
    amount = _chem_alias_value(question, ("amount", "number of moles", "moles"), amount_units)
    if amount is None:
        amount = _chem_match_value(question, amount_units)
    concentration = _chem_alias_value(question, ("concentration",), concentration_units)
    if concentration is None:
        concentration = _chem_match_value(question, concentration_units)
    volume_dm3 = _chem_alias_value(question, ("volume",), volume_units)
    if volume_dm3 is None:
        volume_dm3 = _chem_match_value(question, volume_units)

    wants_particles = any(term in target for term in ("particles", "molecules", "atoms", "ions", "formula units"))
    if wants_particles:
        if amount is None and mass_g is not None and molar_mass:
            amount = mass_g / molar_mass
        if amount is not None:
            particles = amount * AVOGADRO_CONSTANT
            species = "particles"
            for word in ("molecules", "atoms", "ions", "formula units"):
                if word in target:
                    species = word
                    break
            return format_sympy_answer(
                f"Find the number of {species}.",
                "Use N = nNₐ, where Nₐ = 6.022 × 10²³ mol⁻¹.",
                [f"n = {amount:.6g} mol.", f"N = {amount:.6g} × 6.02214076 × 10²³.", f"N = {particles:.6g}."],
                f"N = {particles:.6g} {species}",
                "Particle counts are dimensionless counts; check that any mass was first converted to moles.",
            )

    # n = m / M and m = nM
    if any(term in lower for term in ("mole", "amount of substance", "stoichiometr")) or "amounts of substance" in lower:
        if any(term in target for term in ("moles", "amount", "mol")) and mass_g is not None and molar_mass:
            amount_value = mass_g / molar_mass
            return format_sympy_answer(
                "Find the amount of substance in moles.",
                "Use n = m/M.",
                [f"m = {mass_g:.6g} g.", f"M = {molar_mass:.6g} g mol⁻¹.", f"n = {mass_g:.6g}/{molar_mass:.6g} = {amount_value:.6g} mol."],
                f"n = {amount_value:.6g} mol",
                "Multiplying the answer by the molar mass should recover the original mass.",
            )
        if "mass" in target and amount is not None and molar_mass:
            mass_value = amount * molar_mass
            return format_sympy_answer(
                "Find the mass of substance.",
                "Use m = nM.",
                [f"n = {amount:.6g} mol.", f"M = {molar_mass:.6g} g mol⁻¹.", f"m = {amount:.6g} × {molar_mass:.6g} = {mass_value:.6g} g."],
                f"m = {mass_value:.6g} g",
                "Dividing the mass by the molar mass should recover the number of moles.",
            )

    # c = n / V, with V in dm^3.
    concentration_context = any(term in lower for term in ("concentration", "mol dm", "solution", "dilut"))
    if concentration_context:
        if "concentration" in target and amount is not None and volume_dm3 not in (None, 0):
            value = amount / volume_dm3
            return format_sympy_answer(
                "Find the molar concentration.",
                "Use c = n/V with volume in dm³.",
                [f"n = {amount:.6g} mol.", f"V = {volume_dm3:.6g} dm³.", f"c = {amount:.6g}/{volume_dm3:.6g} = {value:.6g} mol dm⁻³."],
                f"c = {value:.6g} mol dm⁻³",
                "For cm³, divide by 1000 before using c = n/V.",
            )
        if any(term in target for term in ("moles", "amount")) and concentration is not None and volume_dm3 is not None:
            value = concentration * volume_dm3
            return format_sympy_answer(
                "Find the amount of solute.",
                "Use n = cV with volume in dm³.",
                [f"c = {concentration:.6g} mol dm⁻³.", f"V = {volume_dm3:.6g} dm³.", f"n = {concentration:.6g} × {volume_dm3:.6g} = {value:.6g} mol."],
                f"n = {value:.6g} mol",
                "Check that the volume was converted to dm³.",
            )
        if "volume" in target and concentration not in (None, 0) and amount is not None:
            value = amount / concentration
            return format_sympy_answer(
                "Find the solution volume.",
                "Use V = n/c.",
                [f"n = {amount:.6g} mol.", f"c = {concentration:.6g} mol dm⁻³.", f"V = {amount:.6g}/{concentration:.6g} = {value:.6g} dm³."],
                f"V = {value:.6g} dm³",
                "Multiply by 1000 to express the result in cm³.",
            )

    # Molar gas volume at room conditions, only when the wording explicitly says RTP/room conditions.
    if any(term in lower for term in ("rtp", "room temperature and pressure", "room conditions", "molar gas volume")):
        gas_volume = volume_dm3
        if "volume" in target and amount is not None:
            value = amount * 24.0
            return format_sympy_answer(
                "Find the gas volume at RTP.",
                "At RTP, use molar gas volume ≈ 24.0 dm³ mol⁻¹.",
                [f"n = {amount:.6g} mol.", f"V = {amount:.6g} × 24.0 = {value:.6g} dm³."],
                f"V = {value:.6g} dm³",
                "Use 24.0 dm³ mol⁻¹ only when the question specifies RTP or room conditions.",
            )
        if any(term in target for term in ("moles", "amount")) and gas_volume is not None:
            value = gas_volume / 24.0
            return format_sympy_answer(
                "Find the amount of gas at RTP.",
                "At RTP, use n = V/24.0 when V is in dm³.",
                [f"V = {gas_volume:.6g} dm³.", f"n = {gas_volume:.6g}/24.0 = {value:.6g} mol."],
                f"n = {value:.6g} mol",
                "Use the molar volume stated by the exam if it differs from 24.0 dm³ mol⁻¹.",
            )
    return None


def chemistry_ideal_gas_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("ideal gas", "pv = nrt", "gas equation")) and not (
        "gas" in lower and any(term in lower for term in ("pressure", "kpa", "pa", "atm")) and any(term in lower for term in ("temperature", " kelvin", " k", "°c"))
    ):
        return None
    target = _chem_target(question)
    pressure = _chem_alias_value(question, ("pressure", "p"), ((r"MPa\b", 1e6), (r"kPa\b", 1000.0), (r"Pa\b", 1.0), (r"atm\b", 101325.0)))
    volume_units = ((r"m\s*(?:\^?\s*3|³)\b", 1.0), (r"dm\s*(?:\^?\s*3|³)\b", 1e-3), (r"cm\s*(?:\^?\s*3|³)\b", 1e-6), (r"mL\b", 1e-6), (r"L\b", 1e-3))
    volume = _chem_alias_value(question, ("volume", "v"), volume_units)
    amount = _chem_alias_value(question, ("amount", "moles", "n"), ((r"mol\b", 1.0),))
    temperature_units = ((r"K\b", 1.0), (r"°?C\b", 1.0))
    temperature = _chem_alias_value(question, ("temperature", "t"), temperature_units)
    pressure = pressure if pressure is not None else _chem_match_value(question, ((r"MPa\b", 1e6), (r"kPa\b", 1000.0), (r"Pa\b", 1.0), (r"atm\b", 101325.0)))
    volume = volume if volume is not None else _chem_match_value(question, volume_units)
    amount = amount if amount is not None else _chem_match_value(question, ((r"mol\b", 1.0),))
    temperature = temperature if temperature is not None else _chem_match_value(question, temperature_units)
    celsius_match = re.search(rf"({NUMBER_RE})\s*°?C\b", clean_math_text(question), flags=re.I)
    if celsius_match:
        temperature = float(celsius_match.group(1)) + 273.15
    values = {"pressure": pressure, "volume": volume, "amount": amount, "temperature": temperature}
    missing = [name for name, value in values.items() if value is None]
    requested = next((name for name in values if name in target), None)
    if requested is None and len(missing) == 1:
        requested = missing[0]
    try:
        if requested == "pressure" and None not in (volume, amount, temperature) and volume:
            value = amount * GAS_CONSTANT * temperature / volume
            unit = "Pa"
        elif requested == "volume" and None not in (pressure, amount, temperature) and pressure:
            value = amount * GAS_CONSTANT * temperature / pressure
            unit = "m³"
        elif requested == "amount" and None not in (pressure, volume, temperature) and temperature:
            value = pressure * volume / (GAS_CONSTANT * temperature)
            unit = "mol"
        elif requested == "temperature" and None not in (pressure, volume, amount) and amount:
            value = pressure * volume / (amount * GAS_CONSTANT)
            unit = "K"
        else:
            return None
    except TypeError:
        return None
    known = [f"{name} = {val:.6g}" for name, val in values.items() if val is not None]
    return format_sympy_answer(
        f"Find the gas {requested}.",
        "Use pV = nRT with p in Pa, V in m³, T in K and R = 8.314 J mol⁻¹ K⁻¹.",
        [*known, f"Rearranging pV = nRT gives {requested} = {value:.6g} {unit}."],
        f"{requested} = {value:.6g} {unit}",
        "Check all SI-unit conversions, especially dm³ to m³ and °C to K.",
    )


def chemistry_yield_solver(question: str) -> str | None:
    lower = question.lower()
    if "percentage yield" not in lower and "% yield" not in lower:
        return None
    mass_units = ((r"kg\b", 1000.0), (r"g\b", 1.0), (r"mg\b", 0.001))
    actual = _chem_alias_value(question, ("actual yield", "actual mass"), mass_units)
    theoretical = _chem_alias_value(question, ("theoretical yield", "theoretical mass", "maximum yield"), mass_units)
    if actual is None or theoretical in (None, 0):
        return None
    value = actual / theoretical * 100.0
    return format_sympy_answer(
        "Find the percentage yield.",
        "Use percentage yield = actual yield ÷ theoretical yield × 100%.",
        [f"Actual yield = {actual:.6g} g.", f"Theoretical yield = {theoretical:.6g} g.", f"Percentage yield = {actual:.6g}/{theoretical:.6g} × 100 = {value:.6g}%."],
        f"Percentage yield = {value:.6g}%",
        "A normal experimental percentage yield should not exceed 100%; if it does, check purity, drying and units.",
    )


def chemistry_calorimetry_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("specific heat capacity", "calorimetry", "q = mc", "temperature change", "heated by", "cooled by")):
        return None
    mass = _chem_alias_value(question, ("mass", "mass of solution", "mass of water"), ((r"kg\b", 1000.0), (r"g\b", 1.0)))
    if mass is None:
        mass = _chem_match_value(question, ((r"kg\b", 1000.0), (r"g\b", 1.0)))
    capacity_units = ((r"J\s*g\s*(?:\^?\s*-1|⁻¹)\s*K\s*(?:\^?\s*-1|⁻¹)", 1.0), (r"J\s*kg\s*(?:\^?\s*-1|⁻¹)\s*K\s*(?:\^?\s*-1|⁻¹)", 0.001))
    capacity = _chem_alias_value(question, ("specific heat capacity",), capacity_units)
    if capacity is None:
        capacity = _chem_match_value(question, capacity_units)
    delta_t = _chem_alias_value(question, ("temperature change", "change in temperature", "delta t"), ((r"K\b", 1.0), (r"°?C\b", 1.0)))
    if delta_t is None:
        pair = re.search(rf"from\s*({NUMBER_RE})\s*°?C\s*to\s*({NUMBER_RE})\s*°?C", clean_math_text(question), flags=re.I)
        if pair:
            delta_t = abs(float(pair.group(2)) - float(pair.group(1)))
    if delta_t is None:
        change = re.search(rf"(?:heated|cooled|(?:temperature\s+)?(?:increased|decreased|rises?|rose|falls?|fell|changes?|changed))\s+by\s*({NUMBER_RE})\s*°?C", clean_math_text(question), flags=re.I)
        if change:
            delta_t = abs(float(change.group(1)))
    if mass is None or capacity is None or delta_t is None:
        return None
    q = mass * capacity * delta_t
    return format_sympy_answer(
        "Find the heat energy transferred.",
        "Use q = mcΔT.",
        [f"m = {mass:.6g} g.", f"c = {capacity:.6g} J g⁻¹ K⁻¹.", f"ΔT = {delta_t:.6g} K.", f"q = {mass:.6g} × {capacity:.6g} × {delta_t:.6g} = {q:.6g} J."],
        f"q = {q:.6g} J",
        "For an exothermic reaction, the reaction enthalpy has the opposite sign to the heat gained by the surroundings.",
    )

def chemistry_element_answer(question: str) -> str | None:
    lower = question.lower()
    matched: dict[str, Any] | None = None
    for name, item in ELEMENTS_BY_NAME.items():
        if re.search(rf"\b{re.escape(name)}\b", lower):
            matched = item
            break
    if matched is None:
        for symbol, item in ELEMENTS_BY_SYMBOL.items():
            if re.search(rf"(?<![A-Za-z]){re.escape(symbol)}(?![a-z])", question):
                matched = item
                break
    if matched is None:
        return None
    name = matched.get("name")
    symbol = matched.get("symbol")
    group = matched.get("group", "f-block")
    period = matched.get("period")
    mass = matched.get("atomic_mass")
    config = matched.get("electron_configuration")
    category = str(matched.get("category", "element")).replace("-", " ")
    oxidation = matched.get("oxidation_hint")
    return (
        f"1. Element identity\n{name} ({symbol}) has atomic number {matched.get('atomic_number')} and relative atomic mass about {mass}.\n\n"
        f"2. Periodic-table position\nIt is in group {group}, period {period}, and is classified as a {category}.\n\n"
        f"3. Electron structure\nElectron configuration: {config}. This position helps predict bonding, ion formation and reactivity.\n\n"
        f"4. Oxidation-state guidance\n{oxidation}. Always confirm the oxidation number from the compound or reaction being studied.\n\n"
        "5. A Level check\nConnect the electron configuration to effective nuclear charge, shielding, atomic radius, first ionisation energy and the type of bonding formed."
    )


def local_chemistry_solver(question: str, topic: str = "General chemistry") -> str | None:
    lower = question.lower()
    equation = extract_equation(question)
    if equation and ("balance" in lower or "equation" in lower or "reaction" in lower or "->" in equation or "→" in question):
        try:
            balanced, atom_check = balance_equation(equation)
            return (
                "1. What the question is asking\nBalance the chemical equation using the smallest whole-number coefficients.\n\n"
                "2. Key concept\nAtoms are conserved. Coefficients may change, but subscripts inside chemical formulae must not change.\n\n"
                f"3. Step-by-step working\n• Identify each element on both sides.\n• Solve the atom-balance relationships together.\n• Reduce the coefficients to the smallest whole-number ratio.\n• Atom check: {format_atom_check(atom_check)}.\n\n"
                f"4. Final answer\n{balanced}\n\n"
                "5. Quick check\nCount every element again on both sides. Charge should also balance for ionic equations."
            )
        except (ValueError, RuntimeError):
            pass

    if any(term in lower for term in ("molar mass", "molecular mass", "formula mass", "relative formula mass", "mr of", "mᵣ")):
        formula = find_formula_candidate(question)
        if formula:
            try:
                return molar_mass_answer(formula)
            except ValueError:
                pass

    if "ph" in lower or "poh" in lower:
        h_match = re.search(r"\[\s*h\s*\+\s*\]\s*(?:=|is)?\s*([^,;\n]+)", question, flags=re.I)
        oh_match = re.search(r"\[\s*oh\s*-\s*\]\s*(?:=|is)?\s*([^,;\n]+)", question, flags=re.I)
        if h_match:
            value = parse_scientific_number(h_match.group(1))
            if value and value > 0:
                ph = -log10(value)
                return format_sympy_answer(
                    "Find pH from the hydrogen-ion concentration.",
                    "Use pH = −log₁₀[H⁺].",
                    [f"[H⁺] = {value:g} mol dm⁻³.", f"pH = −log₁₀({value:g}).", f"pH = {ph:.4g}."],
                    f"pH = {ph:.4g}",
                    "A concentration below 1 mol dm⁻³ normally gives a positive pH; check significant figures against the concentration data.",
                )
        if oh_match:
            value = parse_scientific_number(oh_match.group(1))
            if value and value > 0:
                poh = -log10(value)
                ph = 14.0 - poh
                return format_sympy_answer(
                    "Find pH from the hydroxide-ion concentration at 25 °C.",
                    "Use pOH = −log₁₀[OH⁻], then pH + pOH = 14.00.",
                    [f"[OH⁻] = {value:g} mol dm⁻³.", f"pOH = {poh:.4g}.", f"pH = 14.00 − {poh:.4g} = {ph:.4g}."],
                    f"pH = {ph:.4g}",
                    "This 14.00 relationship assumes approximately 25 °C.",
                )
        # Weak monoprotic acid: Ka = x^2/(c-x). This is within A Level scope.
        ka_match = re.search(rf"\bK[aA]\s*=\s*({NUMBER_RE}(?:\s*[xX*]\s*10\s*\^?\s*[+-]?\d+)?)", question)
        concentration = _chem_match_value(question, ((r"mol\s*dm\s*\^?\s*-3\b", 1.0), (r"mol\s*/\s*L\b", 1.0)))
        ka = parse_scientific_number(ka_match.group(1)) if ka_match else None
        if ka and concentration and any(term in lower for term in ("weak acid", "ka", "acid dissociation")):
            h = (-ka + (ka * ka + 4 * ka * concentration) ** 0.5) / 2
            if h > 0:
                ph = -log10(h)
                return format_sympy_answer(
                    "Find the pH of a weak monoprotic acid.",
                    "Use Kₐ = [H⁺]²/(c − [H⁺]) and solve the quadratic rather than assuming dissociation is always negligible.",
                    [f"Kₐ = {ka:.6g}.", f"Initial acid concentration c = {concentration:.6g} mol dm⁻³.", f"[H⁺] = {h:.6g} mol dm⁻³.", f"pH = −log₁₀({h:.6g}) = {ph:.5g}."],
                    f"pH = {ph:.5g}",
                    "Check whether [H⁺] is small compared with the initial acid concentration.",
                )

    for solver in (chemistry_yield_solver, chemistry_calorimetry_solver, chemistry_ideal_gas_solver, chemistry_amounts_solver):
        answer = solver(question)
        if answer:
            return answer

    if any(term in lower for term in ("element", "periodic", "electron configuration", "oxidation state", "atomic number")):
        element_answer = chemistry_element_answer(question)
        if element_answer:
            return element_answer

    topic_guides = {
        "atomic structure": ("protons, neutrons, electrons, isotopes and electron configuration", "Use proton number, nucleon number and shell/subshell occupancy carefully."),
        "amounts of substance": ("moles, molar mass, concentration, gas volume and stoichiometric ratios", "Convert all data to consistent units before using n = m/M or c = n/V."),
        "bonding and structure": ("ionic, covalent and metallic bonding; shape, polarity and intermolecular forces", "Link microscopic structure to melting point, conductivity and solubility."),
        "energetics": ("enthalpy changes, Hess cycles, calorimetry and bond enthalpies", "State the sign convention and keep reactant/product directions consistent."),
        "kinetics": ("collision theory, rate equations, activation energy and catalysts", "Distinguish a faster rate from a changed equilibrium position."),
        "equilibria": ("dynamic equilibrium, Kc/Kp and Le Chatelier's principle", "Write the equilibrium expression from the balanced equation and omit pure solids/liquids."),
        "acids, bases and buffers": ("Brønsted–Lowry acids/bases, Ka, pH and buffer action", "Track conjugate pairs and use concentrations appropriate to the equilibrium model."),
        "redox and electrochemistry": ("oxidation numbers, half-equations and electrode potentials", "Balance atoms first, then charge and electrons; combine half-equations with equal electrons."),
        "periodicity": ("effective nuclear charge, shielding, radius, ionisation energy and electronegativity", "Explain trends using attraction, distance and shielding—not only memorised direction."),
        "inorganic chemistry": ("periodic trends, Group 2, Group 17, nitrogen/sulfur chemistry and transition-element reactions where required by the selected syllabus", "Use exact reagents, observations, ionic equations and conditions; do not apply organic mechanism rules."),
        "organic chemistry": ("functional groups, mechanisms, reagents, conditions and stereochemistry", "Show curly-arrow electron movement and identify nucleophile, electrophile and leaving group."),
        "analytical chemistry": ("mass spectra, IR, NMR and chromatography", "Use every peak, integration, splitting pattern and chemical shift together rather than in isolation."),
    }
    topic_lower = topic.lower().strip()
    key = next((name for name in topic_guides if topic_lower == name or re.search(rf"\b{re.escape(name)}\b", lower)), None)
    if key:
        concept, check = topic_guides[key]
        return (
            f"1. Topic identified\nThis is an IGCSE/AS/A Level chemistry question about {key}.\n\n"
            f"2. Relevant syllabus ideas\nFocus on {concept}.\n\n"
            "3. What is still needed\nThe wording does not contain enough structured numerical data or a specific reaction/species for the local solver to produce a trustworthy final answer. Provide the exact values, equation, compound, spectrum peaks, or command word from the exam question.\n\n"
            f"4. Check before solving\n{check}"
        )
    return None


# ---------------- Local biology calculator ----------------

CHI_SQUARED_CRITICAL_005 = {
    1: 3.841,
    2: 5.991,
    3: 7.815,
    4: 9.488,
    5: 11.070,
    6: 12.592,
    7: 14.067,
    8: 15.507,
    9: 16.919,
    10: 18.307,
}


def _bio_alias_value(
    text: str,
    aliases: tuple[str, ...],
    units: tuple[tuple[str, float], ...] = (),
) -> float | None:
    return _chem_alias_value(text, aliases, units)


def _bio_length_value(text: str, aliases: tuple[str, ...]) -> float | None:
    # All lengths are returned in metres so magnification uses consistent units.
    units = (
        (r"(?:kilometres?|kilometers?|km)\b", 1000.0),
        (r"(?:centimetres?|centimeters?|cm)\b", 0.01),
        (r"(?:millimetres?|millimeters?|mm)\b", 0.001),
        (r"(?:micrometres?|micrometers?|microns?|µm|μm|um)\b", 1e-6),
        (r"(?:nanometres?|nanometers?|nm)\b", 1e-9),
        (r"(?:metres?|meters?|m)\b", 1.0),
    )
    return _bio_alias_value(text, aliases, units)


def _bio_number_after(text: str, aliases: tuple[str, ...]) -> float | None:
    clean = clean_math_text(text)
    for alias in sorted(aliases, key=len, reverse=True):
        match = re.search(rf"\b{re.escape(alias)}\b\s*(?:is|=|of|at|:)?\s*({NUMBER_RE})", clean, flags=re.I)
        if match:
            return float(match.group(1))
    return None


def _bio_list(text: str, label: str) -> list[float]:
    match = re.search(
        rf"\b{re.escape(label)}\b\s*(?:values?|frequencies?|counts?)?\s*(?:are|=|:)?\s*([0-9eE+.,\-\s]+)",
        clean_math_text(text),
        flags=re.I,
    )
    if not match:
        return []
    values: list[float] = []
    for item in re.findall(NUMBER_RE, match.group(1)):
        try:
            values.append(float(item))
        except ValueError:
            pass
    return values


def biology_magnification_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("magnification", "image size", "actual size", "real size")):
        return None
    image_size = _bio_length_value(question, ("image size", "measured image", "drawing size", "photograph size", "cell image", "image"))
    actual_size = _bio_length_value(question, ("actual size", "real size", "specimen size", "object size", "actual object", "real object", "actual cell", "actual specimen"))
    magnification = _bio_alias_value(question, ("magnification",), ((r"x\b", 1.0), (r"times\b", 1.0)))
    target = _chem_target(question)
    if "magnification" in target and image_size is not None and actual_size not in (None, 0):
        value = image_size / actual_size
        return format_sympy_answer(
            "Find the magnification of the image.",
            "Use magnification = image size ÷ actual size, after converting both lengths to the same unit.",
            [f"Image size = {image_size:.6g} m.", f"Actual size = {actual_size:.6g} m.", f"Magnification = {image_size:.6g}/{actual_size:.6g} = {value:.6g}."],
            f"Magnification = ×{value:.6g}",
            "Magnification has no unit because it is a ratio of two lengths.",
        )
    if any(term in target for term in ("actual size", "real size", "specimen size")) and image_size is not None and magnification not in (None, 0):
        value = image_size / magnification
        return format_sympy_answer(
            "Find the actual size of the specimen.",
            "Use actual size = image size ÷ magnification.",
            [f"Image size = {image_size:.6g} m.", f"Magnification = ×{magnification:.6g}.", f"Actual size = {image_size:.6g}/{magnification:.6g} = {value:.6g} m."],
            f"Actual size = {value:.6g} m ({value * 1e6:.6g} µm)",
            "Check that the image measurement was converted to the same base unit before division.",
        )
    if "image size" in target and actual_size is not None and magnification is not None:
        value = actual_size * magnification
        return format_sympy_answer(
            "Find the image size.",
            "Use image size = magnification × actual size.",
            [f"Actual size = {actual_size:.6g} m.", f"Magnification = ×{magnification:.6g}.", f"Image size = {magnification:.6g} × {actual_size:.6g} = {value:.6g} m."],
            f"Image size = {value:.6g} m ({value * 1000:.6g} mm)",
            "A microscope image is normally larger than the actual specimen.",
        )
    return None


def biology_percentage_change_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("percentage change", "percent change", "% change", "percentage increase", "percentage decrease")):
        return None
    initial = _bio_number_after(question, ("initial value", "starting value", "initial", "before"))
    final = _bio_number_after(question, ("final value", "ending value", "final", "after"))
    if initial in (None, 0) or final is None:
        pair = re.search(rf"(?:from|increased from|decreased from)\s*({NUMBER_RE})\s*(?:to)\s*({NUMBER_RE})", question, flags=re.I)
        if pair:
            initial, final = float(pair.group(1)), float(pair.group(2))
    if initial in (None, 0) or final is None:
        return None
    change = final - initial
    value = change / initial * 100.0
    direction = "increase" if value >= 0 else "decrease"
    return format_sympy_answer(
        "Find the percentage change.",
        "Use percentage change = (final − initial) ÷ initial × 100%.",
        [f"Initial value = {initial:.6g}.", f"Final value = {final:.6g}.", f"Percentage change = ({final:.6g} − {initial:.6g})/{initial:.6g} × 100 = {value:.6g}%."],
        f"Percentage {direction} = {abs(value):.6g}%",
        "The initial value belongs in the denominator; keep the sign until deciding whether it is an increase or decrease.",
    )


def biology_rate_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("rate", "per minute", "per second", "beats per", "respiration", "photosynthesis", "enzyme activity")):
        return None
    beats = _bio_number_after(question, ("beats", "heart beats", "number of beats"))
    time_seconds = _bio_alias_value(question, ("time", "in", "over"), ((r"minutes?|mins?|min\b", 60.0), (r"seconds?|secs?|s\b", 1.0)))
    if beats is not None and time_seconds not in (None, 0):
        rate = beats / time_seconds * 60.0
        return format_sympy_answer(
            "Find the heart rate.",
            "Use heart rate = number of beats ÷ time in minutes.",
            [f"Beats counted = {beats:.6g}.", f"Time = {time_seconds:.6g} s = {time_seconds / 60:.6g} min.", f"Heart rate = {beats:.6g}/({time_seconds / 60:.6g}) = {rate:.6g} beats min⁻¹."],
            f"Heart rate = {rate:.6g} beats min⁻¹",
            "For a short counting interval, multiply proportionally to obtain one minute.",
        )
    change = _bio_number_after(question, ("change", "amount produced", "oxygen produced", "carbon dioxide produced", "distance moved", "volume"))
    if change is None:
        change = _chem_match_value(question, ((r"cm\s*\^?\s*3\b", 1.0), (r"mm\s*\^?\s*3\b", 0.001), (r"mL\b", 1.0)))
    time = _bio_alias_value(question, ("time", "duration"), ((r"minutes?|mins?|min\b", 60.0), (r"seconds?|secs?|s\b", 1.0), (r"hours?|hrs?|h\b", 3600.0)))
    if change is not None and time not in (None, 0):
        rate = change / time
        return format_sympy_answer(
            "Find the biological rate.",
            "Use rate = change in measured quantity ÷ time.",
            [f"Measured change = {change:.6g}.", f"Time = {time:.6g} s.", f"Rate = {change:.6g}/{time:.6g} = {rate:.6g} per second."],
            f"Rate = {rate:.6g} units s⁻¹",
            "State the measured quantity in the final unit, such as cm³ s⁻¹ or bubbles min⁻¹.",
        )
    return None


def biology_cardiac_output_solver(question: str) -> str | None:
    lower = question.lower()
    if "cardiac output" not in lower and not ("stroke volume" in lower and "heart rate" in lower):
        return None
    stroke_ml = _bio_alias_value(question, ("stroke volume",), ((r"mL(?:\s*beat\s*\^?\s*-1)?\b", 1.0), (r"cm\s*\^?\s*3(?:\s*beat\s*\^?\s*-1)?\b", 1.0), (r"L(?:\s*beat\s*\^?\s*-1)?\b", 1000.0)))
    heart_rate = _bio_alias_value(question, ("heart rate",), ((r"beats?\s*(?:per|/)\s*min(?:ute)?\b", 1.0), (r"min\s*\^?\s*-1\b", 1.0)))
    output = _bio_alias_value(question, ("cardiac output",), ((r"L\s*(?:per|/)\s*min(?:ute)?\b", 1000.0), (r"mL\s*(?:per|/)\s*min(?:ute)?\b", 1.0)))
    target = _chem_target(question)
    if "cardiac output" in target and stroke_ml is not None and heart_rate is not None:
        value_ml = stroke_ml * heart_rate
        return format_sympy_answer(
            "Find cardiac output.",
            "Use cardiac output = stroke volume × heart rate.",
            [f"Stroke volume = {stroke_ml:.6g} mL beat⁻¹.", f"Heart rate = {heart_rate:.6g} beats min⁻¹.", f"Cardiac output = {stroke_ml:.6g} × {heart_rate:.6g} = {value_ml:.6g} mL min⁻¹."],
            f"Cardiac output = {value_ml / 1000:.6g} L min⁻¹",
            "The beat units cancel, leaving volume per minute.",
        )
    if "stroke volume" in target and output is not None and heart_rate not in (None, 0):
        value = output / heart_rate
        return format_sympy_answer(
            "Find stroke volume.",
            "Use stroke volume = cardiac output ÷ heart rate.",
            [f"Cardiac output = {output:.6g} mL min⁻¹.", f"Heart rate = {heart_rate:.6g} beats min⁻¹.", f"Stroke volume = {output:.6g}/{heart_rate:.6g} = {value:.6g} mL beat⁻¹."],
            f"Stroke volume = {value:.6g} mL beat⁻¹",
            "Check that cardiac output and stroke volume use compatible volume units.",
        )
    return None


def biology_capture_recapture_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("capture-mark-recapture", "mark-release-recapture", "marked", "recaptured", "population estimate")):
        return None
    first = _bio_number_after(question, ("first sample", "initially marked", "marked first", "number marked", "marked"))
    second = _bio_number_after(question, ("second sample", "caught second", "total recaptured sample", "sample recaptured", "caught"))
    marked_again = _bio_number_after(question, ("marked recaptured", "marked in second sample", "recaptured marked", "marked again", "recaptured"))
    if None in (first, second, marked_again):
        compact = clean_math_text(question)
        direct = re.search(
            rf"({NUMBER_RE})\s+(?:organisms?\s+)?(?:are\s+)?marked.*?({NUMBER_RE})\s+(?:organisms?\s+)?(?:are\s+)?caught.*?({NUMBER_RE})\s+(?:of\s+them\s+|marked\s+)?(?:are\s+)?recaptured",
            compact,
            flags=re.I,
        )
        if direct:
            first, second, marked_again = (float(direct.group(1)), float(direct.group(2)), float(direct.group(3)))
    if None in (first, second, marked_again) or marked_again == 0:
        return None
    estimate = first * second / marked_again
    return format_sympy_answer(
        "Estimate the population size using capture–mark–recapture.",
        "Use estimated population = (number marked first × total caught second) ÷ marked individuals recaptured.",
        [f"Marked first sample = {first:.6g}.", f"Total second sample = {second:.6g}.", f"Marked animals in second sample = {marked_again:.6g}.", f"Estimate = {first:.6g} × {second:.6g}/{marked_again:.6g} = {estimate:.6g}."],
        f"Estimated population = {estimate:.6g} organisms",
        "The method assumes a closed population, durable marks, thorough mixing and equal recapture probability.",
    )


def biology_hardy_weinberg_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("hardy-weinberg", "hardy weinberg", "allele frequency", "carrier frequency", "q squared", "q²", "p²")):
        return None
    recessive = _bio_number_after(question, ("recessive phenotype frequency", "affected frequency", "q squared", "q²"))
    q = _bio_number_after(question, ("q", "recessive allele frequency"))
    p = _bio_number_after(question, ("p", "dominant allele frequency"))
    if recessive is not None:
        if recessive > 1 and recessive <= 100:
            recessive /= 100.0
        if not (0 <= recessive <= 1):
            return None
        q = sqrt(recessive)
        p = 1.0 - q
    elif q is not None:
        if q > 1 and q <= 100:
            q /= 100.0
        p = 1.0 - q
    elif p is not None:
        if p > 1 and p <= 100:
            p /= 100.0
        q = 1.0 - p
    else:
        return None
    if p is None or q is None or not (0 <= p <= 1 and 0 <= q <= 1):
        return None
    pp, pq2, qq = p * p, 2 * p * q, q * q
    return format_sympy_answer(
        "Find allele and genotype frequencies under Hardy–Weinberg equilibrium.",
        "Use p + q = 1 and p² + 2pq + q² = 1.",
        [f"p = {p:.6g} and q = {q:.6g}.", f"p² = {pp:.6g}.", f"2pq = {pq2:.6g}.", f"q² = {qq:.6g}."],
        f"Dominant homozygous p² = {pp:.6g}; heterozygous carriers 2pq = {pq2:.6g}; recessive homozygous q² = {qq:.6g}",
        "This model assumes a large, randomly mating population with no selection, mutation, migration or genetic drift.",
    )


def biology_chi_squared_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("chi-squared", "chi squared", "χ²", "observed", "expected")):
        return None
    observed = _bio_list(question, "observed")
    expected = _bio_list(question, "expected")
    if not observed or len(observed) != len(expected) or any(value <= 0 for value in expected):
        return None
    contributions = [(o - e) ** 2 / e for o, e in zip(observed, expected)]
    value = sum(contributions)
    df = max(1, len(observed) - 1)
    critical = CHI_SQUARED_CRITICAL_005.get(df)
    conclusion = ""
    if critical is not None:
        conclusion = (
            f"χ² is {'greater' if value > critical else 'not greater'} than the 5% critical value {critical:.3f}; "
            + ("reject the null hypothesis." if value > critical else "do not reject the null hypothesis.")
        )
    steps = [f"Category {index}: ({o:g} − {e:g})²/{e:g} = {part:.6g}." for index, (o, e, part) in enumerate(zip(observed, expected, contributions), start=1)]
    if conclusion:
        steps.append(conclusion)
    return format_sympy_answer(
        "Calculate a chi-squared test statistic.",
        "Use χ² = Σ((observed − expected)² ÷ expected).",
        steps,
        f"χ² = {value:.6g}; degrees of freedom = {df}" + (f"; {conclusion}" if conclusion else ""),
        "Use the significance level and degrees of freedom specified by the exam question; expected counts should normally be sufficiently large.",
    )


def biology_water_potential_solver(question: str) -> str | None:
    lower = question.lower()
    if "water potential" not in lower and "solute potential" not in lower and "ψ" not in lower:
        return None
    solute = _bio_alias_value(question, ("solute potential", "psi s", "ψs"), ((r"MPa\b", 1.0), (r"kPa\b", 0.001), (r"Pa\b", 1e-6)))
    pressure = _bio_alias_value(question, ("pressure potential", "psi p", "ψp"), ((r"MPa\b", 1.0), (r"kPa\b", 0.001), (r"Pa\b", 1e-6)))
    water = _bio_alias_value(question, ("water potential", "psi", "ψ"), ((r"MPa\b", 1.0), (r"kPa\b", 0.001), (r"Pa\b", 1e-6)))
    target = _chem_target(question)
    if "water potential" in target and solute is not None and pressure is not None:
        value = solute + pressure
        return format_sympy_answer(
            "Find the total water potential.",
            "Use Ψ = Ψs + Ψp.",
            [f"Solute potential Ψs = {solute:.6g} MPa.", f"Pressure potential Ψp = {pressure:.6g} MPa.", f"Ψ = {solute:.6g} + {pressure:.6g} = {value:.6g} MPa."],
            f"Water potential Ψ = {value:.6g} MPa",
            "Pure water at standard conditions has Ψ = 0; adding solute makes Ψs negative.",
        )
    if "solute potential" in target and water is not None and pressure is not None:
        value = water - pressure
        return format_sympy_answer(
            "Find the solute potential.",
            "Rearrange Ψ = Ψs + Ψp to Ψs = Ψ − Ψp.",
            [f"Ψ = {water:.6g} MPa.", f"Ψp = {pressure:.6g} MPa.", f"Ψs = {water:.6g} − {pressure:.6g} = {value:.6g} MPa."],
            f"Solute potential Ψs = {value:.6g} MPa",
            "A solution's solute potential should be zero or negative.",
        )
    # A Level solute potential: Ψs = -iCRT, using R = 0.008314 MPa dm³ mol⁻¹ K⁻¹.
    concentration = _bio_alias_value(question, ("concentration", "c"), ((r"mol\s*dm\s*\^?\s*-3\b", 1.0), (r"mol\s*/\s*L\b", 1.0)))
    temperature = _bio_alias_value(question, ("temperature", "t"), ((r"K\b", 1.0), (r"°?C\b", 1.0)))
    ionisation = _bio_number_after(question, ("ionisation constant", "dissociation factor", "i")) or 1.0
    if concentration is not None and temperature is not None and any(term in target for term in ("solute potential", "water potential")):
        celsius_match = re.search(rf"({NUMBER_RE})\s*°?C\b", clean_math_text(question), flags=re.I)
        if celsius_match:
            temperature = float(celsius_match.group(1)) + 273.15
        value = -ionisation * concentration * 0.008314462618 * temperature
        return format_sympy_answer(
            "Find solute potential from concentration and temperature.",
            "Use Ψs = −iCRT, with R = 0.008314 MPa dm³ mol⁻¹ K⁻¹ and T in kelvin.",
            [f"i = {ionisation:.6g}.", f"C = {concentration:.6g} mol dm⁻³.", f"T = {temperature:.6g} K.", f"Ψs = −({ionisation:.6g})({concentration:.6g})(0.00831446)({temperature:.6g}) = {value:.6g} MPa."],
            f"Solute potential Ψs = {value:.6g} MPa",
            "Check whether the exam assumes full dissociation; if not stated for a non-electrolyte, use i = 1.",
        )
    return None


def biology_q10_solver(question: str) -> str | None:
    lower = question.lower()
    if "q10" not in lower and "temperature coefficient" not in lower:
        return None
    rate1 = _bio_number_after(question, ("rate 1", "initial rate", "rate at lower temperature"))
    rate2 = _bio_number_after(question, ("rate 2", "final rate", "rate at higher temperature"))
    temp1 = _bio_number_after(question, ("temperature 1", "initial temperature", "lower temperature"))
    temp2 = _bio_number_after(question, ("temperature 2", "final temperature", "higher temperature"))
    clean = clean_math_text(question)
    if rate1 is None or rate2 is None:
        rate_change = re.search(rf"(?:rate|reaction rate)[^0-9+-]*({NUMBER_RE})\s*(?:to|and then|->)\s*({NUMBER_RE})", clean, flags=re.I)
        if rate_change:
            rate1, rate2 = float(rate_change.group(1)), float(rate_change.group(2))
    delta_t: float | None = None
    if temp1 is not None and temp2 is not None:
        delta_t = temp2 - temp1
    else:
        rise = re.search(rf"temperature\s+(?:rises?|increases?|changes?)\s+by\s*({NUMBER_RE})\s*°?C", clean, flags=re.I)
        if rise:
            delta_t = float(rise.group(1))
    if rate1 in (None, 0) or rate2 is None or delta_t in (None, 0):
        return None
    value = (rate2 / rate1) ** (10.0 / delta_t)
    return format_sympy_answer(
        "Calculate the Q10 temperature coefficient.",
        "Use Q10 = (rate₂/rate₁)^(10/(T₂−T₁)).",
        [f"rate₁ = {rate1:.6g}; rate₂ = {rate2:.6g}.", f"Temperature interval = {delta_t:.6g} °C.", f"Q10 = ({rate2:.6g}/{rate1:.6g})^(10/{delta_t:.6g}) = {value:.6g}."],
        f"Q10 = {value:.6g}",
        "Q10 is a ratio and has no unit; it is usually applied over a limited temperature range before denaturation or other limiting effects dominate.",
    )


def biology_surface_area_volume_solver(question: str) -> str | None:
    lower = question.lower()
    if not any(term in lower for term in ("surface area to volume", "surface area:volume", "sa:v", "surface-area-to-volume")):
        return None
    side = _bio_length_value(question, ("side length", "side", "edge length", "edge"))
    radius = _bio_length_value(question, ("radius",))
    if side not in (None, 0):
        surface = 6 * side * side
        volume = side ** 3
        ratio = surface / volume
        return format_sympy_answer(
            "Find the surface-area-to-volume ratio of a cube.",
            "For a cube, surface area = 6a² and volume = a³.",
            [f"a = {side:.6g} m.", f"Surface area = 6({side:.6g})² = {surface:.6g} m².", f"Volume = ({side:.6g})³ = {volume:.6g} m³.", f"SA:V = {surface:.6g}/{volume:.6g} = {ratio:.6g} m⁻¹."],
            f"Surface-area-to-volume ratio = {ratio:.6g}:1 per metre",
            "Smaller cells have a larger surface-area-to-volume ratio, supporting faster exchange relative to volume.",
        )
    if radius not in (None, 0):
        surface = 4 * 3.141592653589793 * radius ** 2
        volume = 4 / 3 * 3.141592653589793 * radius ** 3
        ratio = surface / volume
        return format_sympy_answer(
            "Find the surface-area-to-volume ratio of a sphere.",
            "For a sphere, surface area = 4πr² and volume = 4πr³/3.",
            [f"r = {radius:.6g} m.", f"Surface area = {surface:.6g} m².", f"Volume = {volume:.6g} m³.", f"SA:V = {ratio:.6g} m⁻¹."],
            f"Surface-area-to-volume ratio = {ratio:.6g}:1 per metre",
            "For a sphere, SA:V simplifies to 3/r.",
        )
    return None


def local_biology_solver(question: str, topic: str = "General biology") -> str | None:
    for solver in (
        biology_magnification_solver,
        biology_percentage_change_solver,
        biology_cardiac_output_solver,
        biology_capture_recapture_solver,
        biology_hardy_weinberg_solver,
        biology_chi_squared_solver,
        biology_water_potential_solver,
        biology_q10_solver,
        biology_surface_area_volume_solver,
        biology_rate_solver,
    ):
        answer = solver(question)
        if answer:
            return answer

    guides = {
        "cell structure": "organelles, microscopy, magnification and differences between prokaryotic and eukaryotic cells",
        "biological molecules": "carbohydrates, lipids, proteins, nucleic acids and the biochemical tests used to identify them",
        "enzymes": "active sites, collision frequency, temperature, pH, inhibitors and rate measurements",
        "cell membranes and transport": "diffusion, facilitated diffusion, osmosis, active transport and water potential",
        "cell division": "the cell cycle, mitosis, meiosis, chromosome behaviour and genetic variation",
        "plant transport": "xylem, phloem, transpiration, translocation and adaptations of roots and leaves",
        "human transport": "blood, vessels, the cardiac cycle, tissue fluid and cardiovascular calculations",
        "gas exchange": "exchange surfaces, ventilation, diffusion gradients and adaptations of lungs, gills and leaves",
        "respiration": "aerobic and anaerobic pathways, ATP yield and respirometer calculations",
        "photosynthesis": "light-dependent reactions, the Calvin cycle, limiting factors and practical rate measurements",
        "homeostasis": "negative feedback, blood glucose, thermoregulation, kidney function and osmoregulation",
        "coordination and response": "neurones, synapses, receptors, hormones and plant responses",
        "inheritance": "Mendelian crosses, linkage, sex linkage, codominance, allele frequencies and Hardy–Weinberg",
        "variation and evolution": "sources of variation, natural selection, speciation and interpreting population data",
        "ecology": "sampling, quadrats, transects, capture–mark–recapture, succession and nutrient cycles",
        "biotechnology": "PCR, electrophoresis, genetic engineering, cloning, fermentation and ethical evaluation",
        "immunity and disease": "pathogens, transmission, immune responses, vaccination and antibiotic resistance",
    }
    topic_lower = topic.lower().strip()
    key = next((name for name in guides if topic_lower == name or re.search(rf"\b{re.escape(name)}\b", question, flags=re.I)), None)
    if key:
        return (
            f"1. Topic identified\nThis is an IGCSE/AS/A Level biology question about {key}.\n\n"
            f"2. Relevant syllabus ideas\nFocus on {guides[key]}.\n\n"
            "3. What is still needed\nThe local calculator needs the exact command word, numerical values, diagram labels, table data or genetic cross from the question before it can give a reliable final answer.\n\n"
            "4. Exam check\nUse precise biological terminology, link structure to function, and quote units and significant figures for every calculated quantity."
        )
    return None


# ---------------- Burmese Unicode / Zawgyi support ----------------

BURMESE_REPLACEMENTS = {
    "ဖြေရှင်း": "solve", "ေျဖရွင္း": "solve", "တွက်ချက်": "calculate", "တြက္ခ်က္": "calculate",
    "တွက်": "calculate", "တြက္": "calculate", "ညှိပါ": "balance", "ညႇိပါ": "balance",
    "ညှိ": "balance", "ညႇိ": "balance", "ဓာတုညီမျှခြင်း": "chemical equation",
    "ဓာတုညီမွ်ျခင္း": "chemical equation", "မော်လ်ဒြပ်ထု": "molar mass", "ေမာ္လ္ျဒပ္ထု": "molar mass",
    "အက်တမ်နံပါတ်": "atomic number", "အက္တမ္နံပါတ္": "atomic number", "အင်အား": "force",
    "အင္အား": "force", "ဒြပ်ထု": "mass", "ျဒပ္ထု": "mass", "အရှိန်မြှင့်": "acceleration",
    "အရွိန္ျမႇင့္": "acceleration", "အလျင်": "velocity", "အလ်င္": "velocity",
    "စွမ်းအင်": "energy", "စြမ္းအင္": "energy", "လှိုင်း": "wave", "လႈိင္း": "wave",
    "ကွဲပြားခြင်း": "differentiate", "ကြဲျပားျခင္း": "differentiate", "အင်တီဂရယ်": "integrate",
    "အင္တီဂရယ္": "integrate", "အကြောင်းရှင်းပြ": "explain", "အေၾကာင္းရွင္းျပ": "explain",
}

# Dependency-free Zawgyi-to-Unicode normalisation for common educational text.
# Latin formulae, mathematical symbols and chemical element symbols are untouched.
_ZG_DIRECT = str.maketrans({
    "\u106A": "\u1009", "\u106B": "\u100A", "\u108F": "\u1014", "\u1090": "\u101B",
    "\u1086": "\u103F", "\u1033": "\u102F", "\u1034": "\u1030",
    "\u1039": "\u103A", "\u103A": "\u103B", "\u103B": "\u103C", "\u103C": "\u103D", "\u103D": "\u103E",
    "\u1087": "\u103E", "\u1088": "\u103E\u102F", "\u1089": "\u103E\u1030", "\u108A": "\u103D\u103E",
    "\u107D": "\u103B", "\u107E": "\u103B", "\u107F": "\u103B", "\u1080": "\u103B",
    "\u1081": "\u103B", "\u1082": "\u103B", "\u1083": "\u103B", "\u1084": "\u103B",
    "\u1094": "\u1037", "\u1095": "\u1037", "\u105A": "\u102B\u103A", "\u108E": "\u102D\u1036",
    "\u1091": "\u100F\u1039\u100D", "\u1092": "\u100B\u1039\u100C", "\u1097": "\u100B\u1039\u100B",
})

_ZG_STACKED = {
    "\u1060": "\u1039\u1000", "\u1061": "\u1039\u1001", "\u1062": "\u1039\u1002",
    "\u1063": "\u1039\u1003", "\u1065": "\u1039\u1005", "\u1066": "\u1039\u1006",
    "\u1067": "\u1039\u1006", "\u1068": "\u1039\u1007", "\u1069": "\u1039\u1008",
    "\u106C": "\u1039\u100B", "\u106D": "\u1039\u100C", "\u106E": "\u1039\u100D",
    "\u106F": "\u1039\u100E", "\u1070": "\u1039\u100F", "\u1071": "\u1039\u1010",
    "\u1072": "\u1039\u1010", "\u1073": "\u1039\u1011", "\u1074": "\u1039\u1011",
    "\u1075": "\u1039\u1012", "\u1076": "\u1039\u1013", "\u1077": "\u1039\u1014",
    "\u1078": "\u1039\u1015", "\u1079": "\u1039\u1016", "\u107A": "\u1039\u1017",
    "\u107B": "\u1039\u1018", "\u107C": "\u1039\u1019", "\u1085": "\u1039\u101C",
}


def import_burmese_tools():
    """Compatibility hook for status reporting; the converter is bundled."""
    return True


def looks_like_zawgyi(text: str) -> bool:
    return bool(re.search(
        r"[\u1060-\u1097]|\u1031[\u1000-\u1021]|\u103B[\u1000-\u1021]|"
        r"[\u1000-\u1021]\u1039(?![\u1000-\u1021])|[\u102D-\u1030\u1032]\u103B",
        text,
    ))


def zawgyi_to_unicode(text: str) -> str:
    """Convert common Zawgyi sequences to Myanmar Unicode entirely offline."""
    value = text

    # Preserve stacked consonants through the legacy-character translation pass.
    placeholders: dict[str, str] = {}
    for index, (source, target) in enumerate(_ZG_STACKED.items()):
        placeholder = chr(0xE000 + index)
        placeholders[placeholder] = target
        value = value.replace(source, placeholder)
    value = value.replace("\u1064", "\uE100")  # kinzi placeholder
    value = value.translate(_ZG_DIRECT)
    for placeholder, target in placeholders.items():
        value = value.replace(placeholder, target)
    value = value.replace("\uE100", "\u1004\u103A\u1039")

    value = re.sub(r"\u1025(?=[\u1039\u102C])", "\u1009", value)
    value = value.replace("\u1025\u102E", "\u1026")

    # Zawgyi commonly places e-vowel and medial ra before the base consonant.
    value = re.sub(r"\u1031([\u1000-\u1021])", lambda m: m.group(1) + "\u1031", value)
    value = re.sub(r"\u103C([\u1000-\u1021])", lambda m: m.group(1) + "\u103C", value)
    value = re.sub(
        r"\u1031\u103C([\u1000-\u1021])",
        lambda m: m.group(1) + "\u103C\u1031",
        value,
    )
    value = re.sub(
        r"\u103C\u1031([\u1000-\u1021])",
        lambda m: m.group(1) + "\u103C\u1031",
        value,
    )

    # Canonical ordering: base, medials, vowels, anusvara, tone/asat.
    value = re.sub(
        r"([\u1000-\u1021])([\u102B-\u1030\u1032\u1036\u1037\u1038]*)(\u103B)",
        lambda m: m.group(1) + m.group(3) + m.group(2),
        value,
    )
    value = re.sub(
        r"([\u1000-\u1021])([\u102B-\u1030\u1032\u1036\u1037\u1038\u103B]*)(\u103C)",
        lambda m: m.group(1) + m.group(3) + m.group(2),
        value,
    )
    value = re.sub(
        r"([\u1000-\u1021])([\u102B-\u1030\u1032\u1036\u1037\u1038\u103B\u103C]*)(\u103D)",
        lambda m: m.group(1) + m.group(3) + m.group(2),
        value,
    )
    value = re.sub(
        r"([\u1000-\u1021])([\u102B-\u1030\u1032\u1036\u1037\u1038\u103B\u103C\u103D]*)(\u103E)",
        lambda m: m.group(1) + m.group(3) + m.group(2),
        value,
    )
    value = re.sub(r"\u1036([\u102D\u102E\u1032])", lambda m: m.group(1) + "\u1036", value)
    value = re.sub(r"\u1037([\u102D-\u1030\u1032\u1036])", lambda m: m.group(1) + "\u1037", value)
    value = re.sub(r"([\u102D-\u1030\u1032\u1036\u1037\u1038])\1+", r"\1", value)
    value = value.replace("\u102F\u1030", "\u102F").replace("\u1030\u102F", "\u1030")
    return value


def normalize_burmese_text(text: str, input_encoding: str = "auto") -> tuple[str, bool, str]:
    encoding = input_encoding.strip().lower()
    should_convert = encoding == "zawgyi" or (encoding == "auto" and looks_like_zawgyi(text))
    normalized = zawgyi_to_unicode(text) if should_convert else text
    converted = normalized != text
    for source, target in sorted(BURMESE_REPLACEMENTS.items(), key=lambda item: len(item[0]), reverse=True):
        normalized = normalized.replace(source, target)
    detected = "zawgyi" if should_convert else ("unicode" if re.search(r"[\u1000-\u109f]", text) else "english")
    return normalized, converted, detected

def cleanup_live_chats() -> None:
    now = time.time()
    expired_sessions = []
    for session_hash, chats in LIVE_CHATS.items():
        expired = [chat_id for chat_id, expiry in chats.items() if expiry < now]
        for chat_id in expired:
            chats.pop(chat_id, None)
        if not chats:
            expired_sessions.append(session_hash)
    for session_hash in expired_sessions:
        LIVE_CHATS.pop(session_hash, None)


def register_live_chat(session_token: str, chat_id: str) -> int:
    safe_chat_id = re.sub(r"[^A-Za-z0-9_-]", "", chat_id)[:100]
    if not safe_chat_id:
        raise ValueError("A valid chat ID is required.")
    session_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()[:24]
    with LIVE_CHAT_LOCK:
        cleanup_live_chats()
        chats = LIVE_CHATS.setdefault(session_hash, {})
        if safe_chat_id not in chats and len(chats) >= MAX_LIVE_CHATS:
            raise ValueError(f"A maximum of {MAX_LIVE_CHATS} live chats is allowed. Close one chat before opening another.")
        chats[safe_chat_id] = time.time() + SESSION_TTL_SECONDS
        return len(chats)


def close_live_chat(session_token: str, chat_id: str) -> None:
    session_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()[:24]
    safe_chat_id = re.sub(r"[^A-Za-z0-9_-]", "", chat_id)[:100]
    with LIVE_CHAT_LOCK:
        chats = LIVE_CHATS.get(session_hash)
        if chats:
            chats.pop(safe_chat_id, None)
            if not chats:
                LIVE_CHATS.pop(session_hash, None)


# ---------------- Permission-based free web search ----------------


class FixedIPHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection that keeps TLS validation/SNI while connecting to a DoH-resolved IP."""

    def __init__(self, host: str, ip_address: str, timeout: float = 12.0) -> None:
        super().__init__(host, timeout=timeout, context=ssl.create_default_context())
        self.ip_address = ip_address

    def connect(self) -> None:
        sock = socket.create_connection((self.ip_address, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


DOH_BOOTSTRAPS = (
    ("dns.google", "8.8.8.8", "/resolve"),
    ("dns.google", "8.8.4.4", "/resolve"),
    ("cloudflare-dns.com", "1.1.1.1", "/dns-query"),
    ("cloudflare-dns.com", "1.0.0.1", "/dns-query"),
)


def doh_resolve(hostname: str) -> list[str]:
    if not DNS_FALLBACK_ENABLED:
        return []
    safe_host = hostname.strip().rstrip(".")
    if not safe_host or safe_host.replace(".", "").isdigit():
        return [safe_host] if safe_host else []
    for doh_host, bootstrap_ip, endpoint in DOH_BOOTSTRAPS:
        query = urllib.parse.urlencode({"name": safe_host, "type": "A", "edns_client_subnet": "0.0.0.0/0"})
        conn: FixedIPHTTPSConnection | None = None
        try:
            conn = FixedIPHTTPSConnection(doh_host, bootstrap_ip, timeout=5.0)
            conn.request("GET", endpoint + "?" + query, headers={"Accept": "application/dns-json, application/json", "User-Agent": "tutor-Chatbot-DNS/1.0"})
            response = conn.getresponse()
            data = response.read(200_000)
            if response.status != 200:
                continue
            payload = json.loads(data.decode("utf-8", errors="replace"))
            answers = payload.get("Answer", []) if isinstance(payload, dict) else []
            ips = [str(item.get("data")) for item in answers if isinstance(item, dict) and int(item.get("type", 0)) == 1]
            if ips:
                return ips
        except (OSError, ValueError, json.JSONDecodeError, http.client.HTTPException):
            continue
        finally:
            if conn is not None:
                conn.close()
    return []


def request_bytes(
    url: str,
    *,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    method: str | None = None,
    timeout: float = 12.0,
    max_bytes: int = 1_500_000,
    redirects: int = 3,
) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), dict(response.headers.items()), response.read(max_bytes)
    except urllib.error.HTTPError as exc:
        return int(exc.code), dict(exc.headers.items()) if exc.headers else {}, exc.read(max_bytes)
    except (urllib.error.URLError, socket.gaierror) as original_error:
        if not DNS_FALLBACK_ENABLED:
            raise original_error

    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise RuntimeError("DNS fallback supports HTTPS search endpoints only.")
    ips = doh_resolve(parsed.hostname)
    if not ips:
        raise RuntimeError(f"Could not resolve {parsed.hostname} using system DNS, Google DNS or Cloudflare DNS.")
    path = urllib.parse.urlunparse(("", "", parsed.path or "/", parsed.params, parsed.query, ""))
    last_error: Exception | None = None
    for ip_address in ips[:4]:
        conn: FixedIPHTTPSConnection | None = None
        try:
            conn = FixedIPHTTPSConnection(parsed.hostname, ip_address, timeout=timeout)
            request_headers = dict(headers or {})
            request_headers.setdefault("Host", parsed.hostname)
            conn.request(method or ("POST" if data is not None else "GET"), path, body=data, headers=request_headers)
            response = conn.getresponse()
            payload = response.read(max_bytes)
            response_headers = {key: value for key, value in response.getheaders()}
            if response.status in {301, 302, 303, 307, 308} and redirects > 0:
                location = response_headers.get("Location") or response_headers.get("location")
                if location:
                    return request_bytes(
                        urllib.parse.urljoin(url, location),
                        data=None if response.status == 303 else data,
                        headers=headers,
                        method="GET" if response.status == 303 else method,
                        timeout=timeout,
                        max_bytes=max_bytes,
                        redirects=redirects - 1,
                    )
            return int(response.status), response_headers, payload
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            last_error = exc
        finally:
            if conn is not None:
                conn.close()
    raise RuntimeError(f"HTTPS request failed after DNS-over-HTTPS resolution: {last_error}")


class DuckDuckGoHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None
        self.capture_title = False
        self.capture_snippet = False

    @staticmethod
    def classes(attrs: list[tuple[str, str | None]]) -> set[str]:
        value = dict(attrs).get("class") or ""
        return set(value.split())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = self.classes(attrs)
        attributes = dict(attrs)
        if tag == "a" and "result__a" in classes:
            if self.current and self.current.get("title"):
                self.results.append(self.current)
            self.current = {"title": "", "url": attributes.get("href") or "", "snippet": ""}
            self.capture_title = True
        elif self.current is not None and ("result__snippet" in classes or "result-snippet" in classes):
            self.capture_snippet = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.capture_title:
            self.capture_title = False
        if tag in {"a", "div", "span"} and self.capture_snippet:
            self.capture_snippet = False

    def handle_data(self, data: str) -> None:
        if self.current is None:
            return
        text = re.sub(r"\s+", " ", unescape(data)).strip()
        if not text:
            return
        if self.capture_title:
            self.current["title"] = (self.current.get("title", "") + " " + text).strip()
        elif self.capture_snippet:
            self.current["snippet"] = (self.current.get("snippet", "") + " " + text).strip()

    def close(self) -> None:
        super().close()
        if self.current and self.current.get("title"):
            self.results.append(self.current)
            self.current = None


def clean_duckduckgo_url(url: str) -> str:
    value = unescape(url)
    if value.startswith("//"):
        value = "https:" + value
    parsed = urllib.parse.urlparse(value)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        target = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
        if target:
            return urllib.parse.unquote(target)
    return value


def duckduckgo_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    query = query.strip()[:500]
    if not query:
        raise ValueError("A search query is required.")
    payload = urllib.parse.urlencode({"q": query}).encode("utf-8")
    status, _headers, body = request_bytes(
        "https://html.duckduckgo.com/html/",
        data=payload,
        headers={
            "User-Agent": "Mozilla/5.0 (tutor Chatbot; educational local search)",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "text/html,application/xhtml+xml",
        },
        method="POST",
        timeout=12,
    )
    if status >= 400:
        raise RuntimeError(f"DuckDuckGo returned HTTP {status}.")
    html = body.decode("utf-8", errors="replace")
    parser = DuckDuckGoHTMLParser()
    parser.feed(html)
    parser.close()
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in parser.results:
        url = clean_duckduckgo_url(item.get("url", ""))
        title = re.sub(r"\s+", " ", item.get("title", "")).strip()
        snippet = re.sub(r"\s+", " ", item.get("snippet", "")).strip()
        if not title or not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        results.append({"title": title[:240], "url": url[:1200], "snippet": snippet[:500], "provider": "DuckDuckGo"})
        if len(results) >= max_results:
            break
    if not results:
        raise RuntimeError("No search results were returned. DuckDuckGo may be unavailable or blocking automated requests.")
    return results


def searxng_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    if not SEARXNG_URL:
        raise RuntimeError("No SearXNG endpoint is configured.")
    url = SEARXNG_URL + "/search?" + urllib.parse.urlencode({"q": query, "format": "json", "safesearch": 1, "language": "en"})
    status, _headers, body = request_bytes(url, headers={"Accept": "application/json", "User-Agent": "tutor Chatbot/7.1"})
    if status >= 400:
        raise RuntimeError(f"SearXNG returned HTTP {status}.")
    payload = json.loads(body.decode("utf-8", errors="replace"))
    raw_results = payload.get("results", []) if isinstance(payload, dict) else []
    results: list[dict[str, str]] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        title = re.sub(r"\s+", " ", str(item.get("title", ""))).strip()
        target = str(item.get("url", "")).strip()
        snippet = re.sub(r"\s+", " ", str(item.get("content", ""))).strip()
        if title and target.startswith(("http://", "https://")):
            results.append({"title": title[:240], "url": target[:1200], "snippet": snippet[:500], "provider": "SearXNG"})
        if len(results) >= max_results:
            break
    if not results:
        raise RuntimeError("SearXNG returned no usable results.")
    return results


def wikipedia_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "srnamespace": 0,
        "srprop": "snippet",
        "srlimit": max_results,
        "format": "json",
        "utf8": 1,
    }
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
    status, _headers, body = request_bytes(url, headers={"Accept": "application/json", "User-Agent": "tutor Chatbot/7.1 educational local app"})
    if status >= 400:
        raise RuntimeError(f"Wikipedia returned HTTP {status}.")
    payload = json.loads(body.decode("utf-8", errors="replace"))
    raw_results = payload.get("query", {}).get("search", []) if isinstance(payload, dict) else []
    results: list[dict[str, str]] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        pageid = item.get("pageid")
        snippet_html = str(item.get("snippet", ""))
        snippet = re.sub(r"<[^>]+>", "", unescape(snippet_html))
        snippet = re.sub(r"\s+", " ", snippet).strip()
        if title and pageid:
            results.append({"title": title[:240], "url": f"https://en.wikipedia.org/?curid={pageid}", "snippet": snippet[:500], "provider": "Wikipedia"})
    if not results:
        raise RuntimeError("Wikipedia returned no matching pages.")
    return results


def free_web_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    query = query.strip()[:500]
    if not query:
        raise ValueError("A search query is required.")
    providers = {
        "searxng": searxng_search,
        "duckduckgo": duckduckgo_search,
        "wikipedia": wikipedia_search,
    }
    errors: list[str] = []
    for provider_name in SEARCH_PROVIDER_ORDER:
        provider = providers.get(provider_name)
        if provider is None:
            continue
        if provider_name == "searxng" and not SEARXNG_URL:
            continue
        try:
            return provider(query, max_results)
        except Exception as exc:
            errors.append(f"{provider_name}: {exc}")
    detail = "; ".join(errors[-3:]) or "no search providers are enabled"
    raise RuntimeError(f"All free search providers failed ({detail}).")


def web_usage_key(session_token: str, chat_id: str) -> tuple[str, str]:
    session_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()[:24]
    safe_chat_id = re.sub(r"[^A-Za-z0-9_-]", "", chat_id)[:100]
    if not safe_chat_id:
        raise ValueError("A valid chat ID is required for web search.")
    return session_hash, safe_chat_id


def cleanup_web_usage() -> None:
    now = time.time()
    expired = [key for key, item in WEB_SEARCH_USAGE.items() if float(item.get("expires", 0)) < now]
    for key in expired:
        WEB_SEARCH_USAGE.pop(key, None)


def get_web_usage(session_token: str, chat_id: str) -> int:
    key = web_usage_key(session_token, chat_id)
    with WEB_SEARCH_LOCK:
        cleanup_web_usage()
        item = WEB_SEARCH_USAGE.get(key)
        return int(item.get("used", 0)) if item else 0


def reserve_web_search(session_token: str, chat_id: str) -> int:
    key = web_usage_key(session_token, chat_id)
    with WEB_SEARCH_LOCK:
        cleanup_web_usage()
        item = WEB_SEARCH_USAGE.setdefault(key, {"used": 0, "expires": time.time() + WEB_SEARCH_TTL_SECONDS})
        used = int(item.get("used", 0))
        if used >= WEB_SEARCH_LIMIT:
            raise ValueError(f"This chat has already used its {WEB_SEARCH_LIMIT} live web searches.")
        used += 1
        item["used"] = used
        item["expires"] = time.time() + WEB_SEARCH_TTL_SECONDS
        return used


def release_web_search(session_token: str, chat_id: str) -> None:
    key = web_usage_key(session_token, chat_id)
    with WEB_SEARCH_LOCK:
        item = WEB_SEARCH_USAGE.get(key)
        if item:
            item["used"] = max(0, int(item.get("used", 0)) - 1)


STEM_SEARCH_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Mathematics": (
        "algebra", "equation", "calculus", "derivative", "differentiate", "integral", "integrate",
        "quadratic", "polynomial", "function", "graph", "trigonometry", "sine", "cosine", "tangent",
        "logarithm", "matrix", "vector", "probability", "statistics", "geometry", "theorem", "formula",
        "factorise", "factorize", "simultaneous", "gradient", "slope", "coordinate", "sequence", "series",
    ),
    "Physics": (
        "physics", "velocity", "speed", "acceleration", "force", "newton", "energy", "joule", "power",
        "watt", "momentum", "impulse", "wave", "frequency", "wavelength", "electric", "voltage", "current",
        "resistance", "ohm", "magnetic", "field", "gravity", "mass", "density", "pressure", "pascal",
        "temperature", "thermal", "kinetic", "potential", "mechanics", "quantum", "nuclear", "radiation",
    ),
    "Chemistry": (
        "chemistry", "chemical", "atom", "atomic", "element", "periodic", "molecule", "compound", "mole",
        "molar", "stoichiometry", "reaction", "equilibrium", "acid", "base", "alkali", "ph", "oxidation",
        "reduction", "redox", "electron configuration", "bond", "ionic", "covalent", "enthalpy", "kinetics",
        "electrolysis", "organic", "inorganic", "spectroscopy", "concentration", "titration", "isotope",
    ),
    "Biology": (
        "biology", "biological", "cell", "organelle", "membrane", "osmosis", "diffusion", "enzyme",
        "photosynthesis", "respiration", "genetics", "inheritance", "allele", "chromosome", "dna", "rna",
        "protein synthesis", "homeostasis", "kidney", "heart", "cardiac", "blood", "immunity", "pathogen",
        "ecology", "population", "ecosystem", "biodiversity", "evolution", "natural selection", "magnification",
        "microscope", "water potential", "chi squared", "hardy weinberg", "capture mark recapture", "q10",
    ),
}

STEM_FORMULA_HINT = re.compile(
    r"(?:[A-Za-z][A-Za-z0-9_()]*\s*=\s*[^.;]{1,100}|"
    r"\b\d+(?:\.\d+)?\s*(?:m/s|m\s*s[-−]?1|kg|N|J|W|Pa|V|A|Ω|Hz|mol|dm[-−]?3|g\s*mol[-−]?1)\b|"
    r"(?:[A-Z][a-z]?\d*){2,}\s*(?:->|→|⇌)\s*(?:[A-Z][a-z]?\d*)+)",
    flags=re.I,
)


def classify_search_result(result: dict[str, str], preferred_subject: str = "") -> tuple[str | None, int]:
    """Classify a public search snippet without sending non-STEM text to calculators."""
    text = f"{result.get('title', '')} {result.get('snippet', '')}".lower()
    scores: dict[str, int] = {}
    for subject, keywords in STEM_SEARCH_KEYWORDS.items():
        score = sum(2 if " " in keyword else 1 for keyword in keywords if keyword in text)
        if subject.lower() == preferred_subject.strip().lower() and score:
            score += 1
        scores[subject] = score
    formula_bonus = 2 if STEM_FORMULA_HINT.search(text) else 0
    if formula_bonus:
        likely = max(scores, key=scores.get)
        scores[likely] += formula_bonus
    best_subject = max(scores, key=scores.get)
    best_score = scores[best_subject]
    # Two independent clues, or one strong multiword/formula clue, are required.
    return (best_subject, best_score) if best_score >= 2 else (None, best_score)


def split_stem_search_results(
    results: list[dict[str, str]], preferred_subject: str = ""
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    stem_results: list[dict[str, str]] = []
    manual_results: list[dict[str, str]] = []
    for result in results:
        category, score = classify_search_result(result, preferred_subject)
        item = dict(result)
        item["category"] = category or "Manual review"
        item["stem_score"] = str(score)
        (stem_results if category else manual_results).append(item)
    return stem_results, manual_results


def calculator_from_search_results(
    question: str,
    subject: str,
    topic: str,
    stem_results: list[dict[str, str]],
) -> tuple[str | None, list[str]]:
    """Feed only classified STEM snippets into the local calculators."""
    if not stem_results:
        return None, []
    context = "\n".join(
        f"[{item.get('category', 'STEM')}] {item.get('title', '')}: {item.get('snippet', '')}"
        for item in stem_results
    )[:12_000]
    combined = f"{question}\n\nVerified STEM search snippets for calculator context:\n{context}"
    categories = sorted({str(item.get("category", "STEM")) for item in stem_results})

    candidates: list[tuple[str, str | None]] = []
    preferred = subject.strip().lower()
    if preferred == "chemistry" or "Chemistry" in categories:
        candidates.append(("Chemistry calculator", local_chemistry_solver(combined, topic)))
    if preferred == "physics" or "Physics" in categories:
        candidates.append(("Physics formula calculator", local_physics_solver(combined)))
    if preferred == "biology" or "Biology" in categories:
        candidates.append(("Biology calculator", local_biology_solver(combined, topic)))
    if preferred == "mathematics" or "Mathematics" in categories:
        candidates.append(("Symbolic maths calculator", local_symbolic_solver(question)))

    # Search snippets may contain a bare chemical equation even when the query did not.
    if "Chemistry" in categories:
        for item in stem_results:
            equation = extract_equation(f"{item.get('title', '')} {item.get('snippet', '')}")
            if equation:
                try:
                    balanced, atom_check = balance_equation(equation)
                    candidates.append((
                        "Chemical-equation balancer",
                        f"Balanced equation found in a STEM search result: {balanced}. "
                        f"Atom check: {format_atom_check(atom_check)}.",
                    ))
                    break
                except (ValueError, RuntimeError):
                    continue

    routed = [label for label, _answer in candidates]
    answer = next((value for _label, value in candidates if value), None)
    return answer, routed


def format_routed_web_results(
    results: list[dict[str, str]],
    used: int,
    question: str,
    subject: str,
    topic: str,
) -> str:
    stem_results, manual_results = split_stem_search_results(results, subject)
    calculator_answer, routed = calculator_from_search_results(question, subject, topic, stem_results)

    lines = [
        f"Live web search ({used}/{WEB_SEARCH_LIMIT})",
        "Public search snippets were filtered locally before calculator use.",
    ]
    if stem_results:
        categories = ", ".join(sorted({str(item.get('category')) for item in stem_results}))
        lines.append(
            f"STEM routing: {len(stem_results)} result(s) classified as {categories} and sent only to the matching local calculator(s)."
        )
        if routed:
            lines.append("Calculator route attempted: " + ", ".join(dict.fromkeys(routed)) + ".")
        if calculator_answer:
            lines.append("Calculator result from the STEM material:\n" + calculator_answer)
        else:
            lines.append(
                "The calculators received the STEM snippets, but no additional expression or complete set of values could be solved safely."
            )
        for index, result in enumerate(stem_results, start=1):
            lines.append(
                f"STEM {index} [{result['category']}]: {result['title']}\n{result['snippet']}\n{result['url']}"
            )
    else:
        lines.append("No search snippet was confidently classified as mathematics, physics, chemistry, or biology, so none was sent to a calculator.")

    if manual_results:
        lines.append(
            f"Manual review: {len(manual_results)} non-STEM or uncertain result(s) were kept separate for the user."
        )
        for index, result in enumerate(manual_results, start=1):
            lines.append(f"Manual {index}: {result['title']}\n{result['snippet']}\n{result['url']}")

    lines.append(
        "Open the source before relying on it. Search snippets can be incomplete, and exam answers should still be checked against the syllabus or textbook."
    )
    return "\n\n".join(lines)


def clean_history(history: list[Any]) -> list[dict[str, str]]:
    cleaned: list[dict[str, str]] = []
    for item in history[-24:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role", "")).strip().lower()
        text = str(item.get("text", "")).strip()
        if role in {"user", "assistant"} and text:
            cleaned.append({"role": role, "text": text[:12_000]})
    return cleaned


def recent_user_context(history: list[dict[str, str]], max_messages: int = 3) -> str:
    messages = [item["text"] for item in history if item.get("role") == "user" and item.get("text")]
    return "\n".join(messages[-max_messages:])


def answer_from_history(question: str, history: list[dict[str, str]]) -> str | None:
    """Answer explicit memory questions from recent local chat turns without a cloud model."""
    user_messages = [item["text"].strip() for item in history if item.get("role") == "user" and item.get("text", "").strip()]
    if not user_messages:
        return None
    lower = question.lower().strip()
    if re.search(r"\b(?:what|which)\s+(?:did|was)\s+i\s+(?:ask|say|write|mention)(?:\s+(?:before|previously|last))?\b", lower) or re.search(r"\b(?:repeat|show)\s+(?:my\s+)?(?:last|previous)\s+(?:question|message)\b", lower):
        last = user_messages[-1]
        return (
            "1. Previous local chat message\n"
            + last
            + "\n\n2. Memory note\nThis was read from this chat's local history on your computer."
        )
    key_match = re.search(r"\bwhat\s+(?:is|was)\s+my\s+(.+?)[?.!]*$", lower)
    if key_match:
        key = re.sub(r"[^a-z0-9 ]", "", key_match.group(1)).strip()
        key_terms = [term for term in key.split() if len(term) > 2]
        for message in reversed(user_messages):
            message_lower = message.lower()
            if key_terms and all(term in message_lower for term in key_terms):
                return (
                    "1. Relevant local chat memory\n"
                    + message
                    + "\n\n2. Memory note\nThis came from a recent message saved for this chat only."
                )
    return None


def relevant_pdf_excerpt(question: str, pdf_text: str, max_chars: int = 6000) -> str:
    if not pdf_text:
        return ""
    clean_pdf = re.sub(r"[\t\r]+", " ", pdf_text)
    chunks = [re.sub(r"\s+", " ", chunk).strip() for chunk in re.split(r"\n{2,}|(?<=[.!?])\s+", clean_pdf)]
    chunks = [chunk for chunk in chunks if len(chunk) >= 20]
    if not chunks:
        return re.sub(r"\s+", " ", pdf_text)[:max_chars]
    stop = {
        "what", "which", "when", "where", "why", "how", "find", "calculate", "explain", "show",
        "from", "with", "this", "that", "the", "and", "for", "into", "using", "question", "answer",
    }
    terms = {
        term
        for term in re.findall(r"[A-Za-z0-9µμ²³⁻+\-]{3,}", question.lower())
        if term not in stop
    }
    scored: list[tuple[int, int, str]] = []
    for index, chunk in enumerate(chunks):
        lower = chunk.lower()
        score = sum(3 for term in terms if term in lower)
        if re.search(r"\b(?:question|q)\s*\d+\b", question, flags=re.I):
            markers = re.findall(r"\b(?:question|q)\s*\d+\b", question, flags=re.I)
            score += 20 * sum(1 for marker in markers if marker.lower() in lower)
        if any(symbol in question for symbol in ("=", "→", "->", "χ", "Ψ")) and any(symbol in chunk for symbol in ("=", "→", "->", "χ", "Ψ")):
            score += 2
        scored.append((score, -index, chunk))
    selected = [item for item in sorted(scored, reverse=True) if item[0] > 0][:8]
    if not selected:
        selected = sorted(scored, key=lambda item: item[1], reverse=True)[:5]
    excerpt = "\n".join(item[2] for item in selected)
    return excerpt[:max_chars]


def build_contextual_question(question: str, history: list[dict[str, str]], pdf_text: str) -> tuple[str, str]:
    history_context = recent_user_context(history)
    pdf_context = relevant_pdf_excerpt(question, pdf_text)
    parts = [question]
    short_or_referential = len(question.split()) < 16 or bool(
        re.search(r"\b(it|that|this|same|previous|above|what if|now|instead|change|continue|again)\b", question, flags=re.I)
    )
    if history_context and short_or_referential:
        parts.append("Previous user questions for context:\n" + history_context)
    if pdf_context:
        parts.append("Relevant text extracted from the selected PDF:\n" + pdf_context)
    return "\n\n".join(parts), pdf_context


def answer_from_pdf(question: str, pdf_excerpt: str) -> str | None:
    if not pdf_excerpt:
        return None
    lower = question.lower()
    direct_reference = any(term in lower for term in ("pdf", "document", "page", "passage", "according to", "attached", "question ", "q"))
    if not direct_reference:
        return None
    return (
        "1. Relevant PDF context\n"
        + pdf_excerpt[:3500]
        + "\n\n2. How to use it\nThe text above is the closest local match to your question. "
        "Use its stated definitions, values and command words; any calculation should still show the formula, substitution and units.\n\n"
        "3. Reliability note\nThis answer is based only on text extracted from the selected PDF. Complex diagrams, tables or scanned pages may need a clearer text-based question."
    )


def study_pack_help(subject: str, topic: str, question: str) -> str | None:
    guides = load_study_guides()
    subject_guides = guides.get(subject, {}) if isinstance(guides, dict) else {}
    if not isinstance(subject_guides, dict):
        return None
    topic_key = next((key for key in subject_guides if key.lower() == topic.lower().strip()), None)
    if topic_key is None:
        q_lower = question.lower()
        topic_key = next((key for key in subject_guides if key.lower() in q_lower), None)
    guide = subject_guides.get(topic_key, {}) if topic_key else {}
    if not isinstance(guide, dict):
        return None
    concepts = guide.get("concepts", [])
    formulae = guide.get("formulae", [])
    checks = guide.get("checks", [])
    lines = [f"Local study-pack guidance for {topic_key}."]
    if concepts:
        lines.append("Key ideas: " + "; ".join(str(item) for item in concepts[:6]) + ".")
    if formulae:
        lines.append("Useful relationships: " + "; ".join(str(item) for item in formulae[:6]) + ".")
    registry = load_study_formulas().get(subject, [])
    if isinstance(registry, list):
        query_text = (question + " " + topic).lower()
        matched = []
        for item in registry:
            if not isinstance(item, dict):
                continue
            terms = [str(item.get("name", "")), *[str(value) for value in item.get("aliases", []) if value]]
            if any(term.lower() in query_text for term in terms if term):
                matched.append(f"{item.get('name')}: {item.get('formula')} [{item.get('units', 'units depend on question')}]")
        if matched:
            lines.append("Calculator references: " + "; ".join(matched[:4]) + ".")
    if checks:
        lines.append("Exam checks: " + "; ".join(str(item) for item in checks[:5]) + ".")
    return "\n\n".join(lines) if len(lines) > 1 else None


def local_tutor(question: str, level: str, subject: str, topic: str, pdf_text: str = "", warnings: list[str] | None = None) -> str:
    warnings = warnings or []
    combined = question
    if pdf_text:
        combined += "\n\nExtracted PDF text:\n" + pdf_text[:PDF_TEXT_MAX_CHARS]

    answer = local_symbolic_solver(question)
    if answer:
        if warnings:
            answer += "\n\nPDF note\n" + "\n".join(f"• {item}" for item in warnings)
        return answer

    if subject.lower() == "chemistry":
        answer = local_chemistry_solver(question, topic)
        if answer:
            if warnings:
                answer += "\n\nPDF note\n" + "\n".join(f"• {item}" for item in warnings)
            return answer

    if subject.lower() == "physics":
        answer = local_physics_solver(question)
        if answer:
            if warnings:
                answer += "\n\nPDF note\n" + "\n".join(f"• {item}" for item in warnings)
            return answer

    if subject.lower() == "biology":
        answer = local_biology_solver(question, topic)
        if answer:
            if warnings:
                answer += "\n\nPDF note\n" + "\n".join(f"• {item}" for item in warnings)
            return answer

    pdf_answer = answer_from_pdf(question, relevant_pdf_excerpt(question, pdf_text))
    if pdf_answer:
        if warnings:
            pdf_answer += "\n\nPDF note\n" + "\n".join(f"• {item}" for item in warnings)
        return pdf_answer

    pack_help = study_pack_help(subject, topic, question)

    pdf_note = ""
    if pdf_text:
        excerpt = re.sub(r"\s+", " ", pdf_text)[:1200]
        pdf_note = f"\n\nThe selected PDF was read locally. Extracted excerpt:\n{excerpt}"
    warning_note = ""
    if warnings:
        warning_note = "\n\nPDF notes:\n" + "\n".join(f"• {item}" for item in warnings)
    return (
        f"1. What the question is asking\nThis is a {level} {subject} question in {topic}. Identify the unknown quantity and every supplied value.\n\n"
        "2. Key concept\nChoose the equation, definition, graph property, or algebraic rule that connects the known values to the unknown.\n\n"
        "3. Step-by-step working\n"
        "• Define each variable and include units.\n"
        "• Write the relevant formula before substituting.\n"
        "• Rearrange symbolically when possible.\n"
        "• Substitute values with units.\n"
        "• Round only at the final step.\n\n"
        "4. Final answer\nLocal Free mode could not confidently identify a complete solvable expression in this wording. "
        "Try writing an explicit equation such as “solve 2x + 5 = 17”, choose the matching subject, or use one of the four permission-based web searches for public reference snippets.\n\n"
        "5. Quick check\nCheck signs, units, significant figures, and whether the result is scientifically reasonable."
        + ("\n\n6. Built-in study pack\n" + pack_help if pack_help else "") + pdf_note + warning_note
    )


def open_storage_folder() -> None:
    path = str(STORAGE_DIR)
    system = platform.system().lower()
    if system == "windows":
        os.startfile(path)  # type: ignore[attr-defined]
    elif system == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class Handler(SimpleHTTPRequestHandler):
    server_version = "TutorChatbotLocal/7.6"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def send_json(self, data: Any, status: int = 200, headers: dict[str, str] | None = None) -> None:
        payload = json_bytes(data)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if headers:
            for key, value in headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def send_binary(self, payload: bytes, content_type: str, filename: str | None = None) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "private, max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'inline; filename="{filename}"')
        self.end_headers()
        self.wfile.write(payload)

    def read_body(self, max_bytes: int = MAX_REQUEST_BYTES) -> bytes:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Invalid request length.") from exc
        if length <= 0 or length > max_bytes:
            raise ValueError(f"Request must be between 1 byte and {max_bytes} bytes.")
        return self.rfile.read(length)

    def read_json(self) -> dict[str, Any]:
        raw = self.read_body(max_bytes=2_000_000)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("A JSON object is required.")
        return data

    def parse_multipart(self) -> list[tuple[str, str, bytes, str]]:
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("multipart/form-data"):
            raise ValueError("multipart/form-data is required.")
        raw = self.read_body(max_bytes=MAX_UPLOAD_BATCH_BYTES + 1_000_000)
        header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
        message = BytesParser(policy=email_policy).parsebytes(header + raw)
        parts: list[tuple[str, str, bytes, str]] = []
        if not message.is_multipart():
            raise ValueError("Invalid multipart upload.")
        for part in message.iter_parts():
            disposition = part.get("Content-Disposition", "")
            if "form-data" not in disposition:
                continue
            name = part.get_param("name", header="Content-Disposition") or ""
            filename = part.get_filename() or ""
            payload = part.get_payload(decode=True) or b""
            mime = part.get_content_type()
            parts.append((name, filename, payload, mime))
        return parts

    def cookie_token(self) -> str:
        raw = self.headers.get("Cookie", "")
        cookie = SimpleCookie()
        try:
            cookie.load(raw)
        except Exception:
            return ""
        morsel = cookie.get("tutor_chatbot_session")
        return morsel.value if morsel else ""

    def require_auth(self) -> bool:
        if not device_binding_ok():
            self.send_json({
                "error": "This installed copy is bound to a different device or its binding files were changed.",
                "binding_status": DEVICE_BINDING_STATE.get("status", "unknown"),
            }, HTTPStatus.LOCKED)
            return False
        if session_is_valid(self.cookie_token()):
            return True
        self.send_json({"error": "Please sign in on this computer first."}, HTTPStatus.UNAUTHORIZED)
        return False

    def end_headers(self) -> None:
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def list_directory(self, path: str) -> None:
        self.send_error(HTTPStatus.NOT_FOUND, "Directory listing is disabled.")
        return None

    @staticmethod
    def static_path_allowed(path: str) -> bool:
        decoded = urllib.parse.unquote(path)
        if "\x00" in decoded or "\\" in decoded or any(part == ".." for part in decoded.split("/")):
            return False
        if decoded in PUBLIC_STATIC_FILES:
            return True
        # Only original study pages are public. Practice banks, source code and local_data remain private.
        return decoded == "/study_pack/INDEX.md" or decoded.startswith("/study_pack/pages/")

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/api/device":
            self.send_json({
                "device_id": APP_DEVICE_ID,
                "platform": platform.system(),
                "registered": bool(load_profiles()),
                "profile_count": len(load_profiles()),
                "binding_status": DEVICE_BINDING_STATE.get("status", "unknown"),
                "binding_ok": device_binding_ok(),
                "bound_device_id": DEVICE_BINDING_STATE.get("bound_device_id", APP_DEVICE_ID),
                "bound_at": DEVICE_BINDING_STATE.get("created_at", ""),
                "guide": {
                    "note": "The server checks this machine directly. Raw hardware identifiers never leave the device and are stored only as one-way hashes.",
                },
            })
            return
        if path == "/api/auth/me":
            token = self.cookie_token()
            chatbot_id = session_chatbot_id(token) if device_binding_ok() else ""
            profile = find_profile(chatbot_id) if chatbot_id else None
            authenticated = bool(profile)
            self.send_json({
                "authenticated": authenticated,
                "registered": bool(load_profiles()),
                "profile_count": len(load_profiles()),
                "device_id": APP_DEVICE_ID,
                "binding_ok": device_binding_ok(),
                "binding_status": DEVICE_BINDING_STATE.get("status", "unknown"),
                "chatbot_id": str(profile.get("chatbot_id", "")) if profile else "",
                "display_name": str(profile.get("display_name", "")) if profile else "",
                "email_present": bool(profile.get("email_present")) if profile else False,
                "phone_present": bool(profile.get("phone_present")) if profile else False,
                "contact_verified": bool(profile.get("contact_verified")) if profile else False,
                "profile_created": profile.get("created_at") if profile else None,
            })
            return
        if path == "/api/study/summary":
            if not self.require_auth():
                return
            self.send_json(study_pack_summary())
            return
        if path == "/api/study/practice":
            if not self.require_auth():
                return
            query = urllib.parse.parse_qs(parsed.query)
            filter_name = str(query.get("filter", ["all"])[0])[:40]
            try:
                limit = int(query.get("limit", ["12"])[0])
            except (TypeError, ValueError):
                limit = 12
            self.send_json({"items": get_practice_questions(filter_name, limit), "study_pack": study_pack_summary()})
            return
        if path == "/api/study/pdf":
            if not self.require_auth():
                return
            query = urllib.parse.parse_qs(parsed.query)
            name = Path(str(query.get("name", [""])[0])).name
            allowed = set(study_pack_summary().get("pdfs", []))
            pdf_path = STUDY_PDF_DIR / name
            if name not in allowed or not pdf_path.is_file():
                self.send_json({"error": "Study PDF not found."}, HTTPStatus.NOT_FOUND)
                return
            self.send_binary(pdf_path.read_bytes(), "application/pdf", name)
            return
        if path == "/api/status":
            if not self.require_auth():
                return
            sympy_available = import_sympy() is not None
            try:
                import pypdf  # type: ignore  # noqa: F401
                pypdf_available = True
            except ImportError:
                pypdf_available = False
            self.send_json({
                "free_web_search": True,
                "search_providers": [item for item in SEARCH_PROVIDER_ORDER if item != "searxng" or SEARXNG_URL],
                "dns_fallback": DNS_FALLBACK_ENABLED,
                "web_search_limit": WEB_SEARCH_LIMIT,
                "max_live_chats": MAX_LIVE_CHATS,
                "local_solver": sympy_available,
                "local_pdf": pypdf_available,
                "biology_calculator": True,
                "performance": {
                    "profile": HARDWARE_PROFILE,
                    "max_server_workers": MAX_SERVER_WORKERS,
                    "practice_db_cache_kib": PRACTICE_DB_CACHE_KIB,
                    "pdf_text_max_chars": PDF_TEXT_MAX_CHARS,
                    "lazy_loaded_study_pack": True,
                },
                "study_pack": study_pack_summary(),
                "burmese_converter": import_burmese_tools() is not None,
                "languages": ["English", "Burmese Unicode", "Zawgyi input"],
                "storage": storage_payload(),
            })
            return
        if path == "/api/storage":
            if not self.require_auth():
                return
            self.send_json(storage_payload())
            return
        if not self.static_path_allowed(path):
            self.send_json({"error": "Not found."}, HTTPStatus.NOT_FOUND)
            return
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/auth/register":
                if not device_binding_ok():
                    self.send_json({
                        "error": "This installed copy is registered to another device or its device binding was changed.",
                        "binding_status": DEVICE_BINDING_STATE.get("status", "unknown"),
                    }, HTTPStatus.LOCKED)
                    return
                data = self.read_json()
                try:
                    profile, recovery_code = create_local_profile(
                        str(data.get("display_name", "")),
                        str(data.get("pin", "")),
                        str(data.get("email", "")),
                        str(data.get("phone", "")),
                    )
                except ValueError as error:
                    self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
                    return
                token = create_session(str(profile["chatbot_id"]))
                cookie = f"tutor_chatbot_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_TTL_SECONDS}"
                self.send_json({
                    "ok": True,
                    "action": "registered",
                    "chatbot_id": profile["chatbot_id"],
                    "display_name": profile["display_name"],
                    "recovery_code": recovery_code,
                    "contact_verified": False,
                    "note": "Save the recovery code. Email and phone are optional local contact matches and are not ownership-verified without an external service.",
                }, headers={"Set-Cookie": cookie})
                return

            if path == "/api/auth/login":
                if not device_binding_ok():
                    self.send_json({
                        "error": "This installed copy is registered to another device or its device binding was changed.",
                        "binding_status": DEVICE_BINDING_STATE.get("status", "unknown"),
                    }, HTTPStatus.LOCKED)
                    return
                data = self.read_json()
                chatbot_id = normalize_chatbot_id(str(data.get("chatbot_id", "")))
                pin = str(data.get("pin", ""))
                profile = find_profile(chatbot_id) if chatbot_id else None
                if not profile or not _credential_matches(pin, str(profile.get("pin_salt", "")), str(profile.get("pin_hash", ""))):
                    self.send_json({"error": "Chatbot ID or PIN is incorrect for this computer."}, HTTPStatus.FORBIDDEN)
                    return
                with PROFILES_LOCK:
                    profiles = _load_profiles_unlocked()
                    for index, item in enumerate(profiles):
                        if hmac.compare_digest(str(item.get("chatbot_id", "")), chatbot_id):
                            item["last_login_at"] = now_iso()
                            item["signature"] = _profile_signature(item)
                            profiles[index] = item
                            _save_profiles_unlocked(profiles)
                            profile = item
                            break
                token = create_session(chatbot_id)
                cookie = f"tutor_chatbot_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_TTL_SECONDS}"
                self.send_json({"ok": True, "action": "signed_in", "chatbot_id": chatbot_id, "display_name": profile.get("display_name", "")}, headers={"Set-Cookie": cookie})
                return

            if path == "/api/auth/recover":
                if not device_binding_ok():
                    self.send_json({"error": "Device binding failed."}, HTTPStatus.LOCKED)
                    return
                data = self.read_json()
                new_pin = str(data.get("new_pin", ""))
                if not validate_pin(new_pin):
                    self.send_json({"error": "Choose a new PIN containing 6 to 12 digits."}, HTTPStatus.BAD_REQUEST)
                    return
                profile = update_profile_pin(str(data.get("chatbot_id", "")), str(data.get("recovery_code", "")), new_pin)
                if not profile:
                    self.send_json({"error": "Chatbot ID or recovery code is incorrect for this computer."}, HTTPStatus.FORBIDDEN)
                    return
                token = create_session(str(profile["chatbot_id"]))
                cookie = f"tutor_chatbot_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_TTL_SECONDS}"
                self.send_json({"ok": True, "action": "recovered", "chatbot_id": profile["chatbot_id"], "display_name": profile.get("display_name", "")}, headers={"Set-Cookie": cookie})
                return

            if path == "/api/auth/logout":
                token = self.cookie_token()
                with SESSIONS_LOCK:
                    SESSIONS.pop(token, None)
                self.send_json({"ok": True}, headers={"Set-Cookie": "tutor_chatbot_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"})
                return

            if not self.require_auth():
                return

            if path == "/api/storage/upload":
                parts = self.parse_multipart()
                file_parts = [(filename, payload, mime) for name, filename, payload, mime in parts if name == "files" and filename]
                if not file_parts:
                    self.send_json({"error": "Choose at least one PDF."}, HTTPStatus.BAD_REQUEST)
                    return
                if len(file_parts) > MAX_UPLOAD_FILES:
                    self.send_json({"error": f"Upload no more than {MAX_UPLOAD_FILES} PDFs at once."}, HTTPStatus.BAD_REQUEST)
                    return
                total = sum(len(payload) for _, payload, _ in file_parts)
                if total > MAX_UPLOAD_BATCH_BYTES:
                    self.send_json({"error": f"The combined PDF upload must not exceed {MAX_UPLOAD_BATCH_MB} MB."}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                    return
                for filename, payload, mime in file_parts:
                    if not filename.lower().endswith(".pdf") or not payload.startswith(b"%PDF-"):
                        self.send_json({"error": f"{filename} is not a valid PDF file."}, HTTPStatus.BAD_REQUEST)
                        return
                if storage_used_bytes() + total > MAX_STORAGE_BYTES:
                    self.send_json({"error": "The 1.5 GB local storage limit would be exceeded. Delete files first."}, HTTPStatus.INSUFFICIENT_STORAGE)
                    return

                uploaded: list[dict[str, Any]] = []
                with FILES_LOCK:
                    index = load_file_index()
                    for filename, payload, _mime in file_parts:
                        file_id = secrets.token_hex(10)
                        original = safe_filename(filename)
                        stored_name = f"{file_id}.pdf"
                        destination = STORAGE_DIR / stored_name
                        destination.write_bytes(payload)
                        item = {
                            "id": file_id,
                            "original_name": original,
                            "stored_name": stored_name,
                            "size": len(payload),
                            "uploaded_at": now_iso(),
                        }
                        index.append(item)
                        uploaded.append(item)
                    save_file_index(index)
                self.send_json({"uploaded": uploaded, "storage": storage_payload()}, HTTPStatus.CREATED)
                return

            if path == "/api/storage/open":
                open_storage_folder()
                self.send_json({"ok": True})
                return

            if path == "/api/chat/close":
                data = self.read_json()
                close_live_chat(self.cookie_token(), str(data.get("chat_id", "")))
                self.send_json({"ok": True})
                return

            if path == "/api/text/normalize":
                data = self.read_json()
                text = str(data.get("text", ""))[:20_000]
                normalized, converted, detected = normalize_burmese_text(text, str(data.get("input_encoding", "auto")))
                self.send_json({"text": normalized, "converted": converted, "detected": detected})
                return

            if path == "/api/tutor":
                data = self.read_json()
                original_question = str(data.get("question", "")).strip()
                level = str(data.get("level", "IGCSE")).strip()[:50]
                subject = str(data.get("subject", "Mathematics")).strip()[:50]
                topic = str(data.get("topic", "General")).strip()[:100]
                language = str(data.get("language", "en")).strip().lower()[:10]
                input_encoding = str(data.get("input_encoding", "auto")).strip().lower()[:20]
                history = data.get("history", [])
                file_ids = data.get("file_ids", [])
                chat_id = str(data.get("chat_id", "")).strip()
                web_permission = bool(data.get("web_permission", False))
                use_web = bool(data.get("use_web", False))
                if not original_question:
                    self.send_json({"error": "Enter a question first."}, HTTPStatus.BAD_REQUEST)
                    return
                if len(original_question) > 20_000:
                    self.send_json({"error": "Please shorten the question to under 20,000 characters."}, HTTPStatus.BAD_REQUEST)
                    return
                if not isinstance(history, list):
                    history = []
                if not isinstance(file_ids, list):
                    file_ids = []
                if len(file_ids) > MAX_UPLOAD_FILES:
                    self.send_json({"error": f"Select no more than {MAX_UPLOAD_FILES} PDFs."}, HTTPStatus.BAD_REQUEST)
                    return

                live_chat_count = register_live_chat(self.cookie_token(), chat_id)
                question, was_converted, detected_encoding = normalize_burmese_text(original_question, input_encoding)
                cleaned_history = clean_history(history)
                if not cleaned_history:
                    try:
                        cleaned_history = load_chat_memory(self.cookie_token(), chat_id)
                    except ValueError:
                        cleaned_history = []

                file_entries: list[tuple[dict[str, Any], Path]] = []
                total_files = 0
                for file_id in file_ids:
                    found = find_file_by_id(str(file_id))
                    if found:
                        file_entries.append(found)
                        total_files += found[1].stat().st_size
                if total_files > MAX_UPLOAD_BATCH_BYTES:
                    self.send_json({"error": f"Selected PDFs exceed the {MAX_UPLOAD_BATCH_MB} MB combined limit."}, HTTPStatus.BAD_REQUEST)
                    return

                pdf_text, warnings = extract_pdf_text([path for _, path in file_entries]) if file_entries else ("", [])
                contextual_question, _pdf_excerpt = build_contextual_question(question, cleaned_history, pdf_text)
                memory_direct = answer_from_history(question, cleaned_history)
                local_direct = local_symbolic_solver(contextual_question)
                if subject.lower() == "physics":
                    local_direct = local_physics_solver(contextual_question) or local_direct
                elif subject.lower() == "chemistry":
                    local_direct = local_chemistry_solver(contextual_question, topic) or local_direct
                elif subject.lower() == "biology":
                    local_direct = local_biology_solver(contextual_question, topic) or local_direct
                answer = memory_direct or local_direct or local_tutor(contextual_question, level, subject, topic, pdf_text, warnings)
                source = "Local Free"
                used = get_web_usage(self.cookie_token(), chat_id)

                if use_web:
                    if not web_permission:
                        self.send_json({"error": "Web search permission is required for this chat."}, HTTPStatus.FORBIDDEN)
                        return
                    used = reserve_web_search(self.cookie_token(), chat_id)
                    try:
                        results = free_web_search(question)
                    except Exception:
                        release_web_search(self.cookie_token(), chat_id)
                        raise
                    answer = answer + "\n\n" + format_routed_web_results(
                        results, used, question, subject, topic
                    )
                    source = "Local Free + Filtered Public Web"

                if language == "mm":
                    answer = "အောက်ပါအဖြေတွင် သင်္ချာနှင့် သိပ္ပံသင်္ကေတများကို အင်္ဂလိပ်ပုံစံဖြင့် ထားရှိပြီး ရှင်းလင်းချက်ကို အဆင့်လိုက် ဖော်ပြထားပါသည်။\n\n" + answer
                if was_converted:
                    answer = "Zawgyi စာသားကို Unicode သို့ စက်တွင်း၌ ပြောင်းပြီး ဖြေဆိုထားပါသည်။\n\n" + answer

                try:
                    save_chat_memory(
                        self.cookie_token(),
                        chat_id,
                        [*cleaned_history, {"role": "user", "text": question}, {"role": "assistant", "text": answer}],
                    )
                except (OSError, ValueError):
                    pass

                self.send_json({
                    "answer": answer,
                    "source": source,
                    "mode": "local",
                    "warnings": warnings,
                    "web_searches_used": used,
                    "web_search_limit": WEB_SEARCH_LIMIT,
                    "live_chats": live_chat_count,
                    "max_live_chats": MAX_LIVE_CHATS,
                    "detected_encoding": detected_encoding,
                    "converted_to_unicode": was_converted,
                })
                return

            self.send_json({"error": "Not found."}, HTTPStatus.NOT_FOUND)
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except RuntimeError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_GATEWAY)
        except Exception as exc:
            self.send_json({"error": f"Unexpected local server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/storage":
            self.send_json({"error": "Not found."}, HTTPStatus.NOT_FOUND)
            return
        if not self.require_auth():
            return
        query = urllib.parse.parse_qs(parsed.query)
        file_id = str(query.get("id", [""])[0])
        if not file_id:
            self.send_json({"error": "File ID is required."}, HTTPStatus.BAD_REQUEST)
            return
        deleted = False
        with FILES_LOCK:
            index = load_file_index()
            kept = []
            for item in index:
                if str(item.get("id")) == file_id:
                    path = STORAGE_DIR / str(item.get("stored_name", ""))
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    deleted = True
                else:
                    kept.append(item)
            save_file_index(kept)
        if not deleted:
            self.send_json({"error": "File not found."}, HTTPStatus.NOT_FOUND)
            return
        self.send_json({"ok": True, "storage": storage_payload()})

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[tutor Chatbot] {self.address_string()} - {fmt % args}")


def open_browser() -> None:
    webbrowser.open(f"http://{HOST}:{PORT}")


class LimitedThreadingHTTPServer(ThreadingHTTPServer):
    """Bound request concurrency so a small dual-core laptop stays responsive."""

    daemon_threads = True
    request_queue_size = 8

    def __init__(self, server_address: tuple[str, int], handler_class: type[SimpleHTTPRequestHandler]) -> None:
        self._worker_slots = threading.BoundedSemaphore(MAX_SERVER_WORKERS)
        super().__init__(server_address, handler_class)

    def process_request(self, request: Any, client_address: Any) -> None:
        self._worker_slots.acquire()
        try:
            super().process_request(request, client_address)
        except Exception:
            self._worker_slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._worker_slots.release()


def main() -> None:
    server = LimitedThreadingHTTPServer((HOST, PORT), Handler)
    print("\ntutor Chatbot is running.")
    print(f"Open: http://{HOST}:{PORT}")
    print(f"Local storage: {STORAGE_DIR}")
    print(f"Device binding: {DEVICE_BINDING_STATE.get('status', 'unknown')} ({APP_DEVICE_ID})")
    print(f"Performance profile: {HARDWARE_PROFILE}; up to {MAX_SERVER_WORKERS} request workers")
    print("Press Ctrl+C to stop.\n")
    if os.environ.get("TUTOR_CHATBOT_NO_BROWSER", os.environ.get("CALMCALC_NO_BROWSER", "")).strip().lower() not in {"1", "true", "yes"}:
        threading.Timer(0.8, open_browser).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping tutor Chatbot.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
