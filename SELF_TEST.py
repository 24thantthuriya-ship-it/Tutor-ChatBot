#!/usr/bin/env python3
"""Offline smoke tests for tutor Chatbot."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import server  # noqa: E402


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> None:
    maths = server.local_symbolic_solver("Solve 3x + 7 = 25 for x") or ""
    require("x = 6" in maths or "6" in maths, "maths solver failed")

    physics = server.local_physics_solver(
        "A force acts on a mass of 4 kg and produces an acceleration of 3 m/s^2. Find the force."
    ) or ""
    require("12" in physics and "N" in physics, "physics solver failed")

    balanced = server.local_chemistry_solver("Balance Fe + O2 -> Fe2O3", "General chemistry") or ""
    require("4Fe + 3O2" in balanced and "2Fe2O3" in balanced, "equation balancer failed")

    molar = server.local_chemistry_solver("Calculate the molar mass of H2SO4", "Amounts of substance") or ""
    require("98" in molar and "g mol" in molar, "molar-mass calculator failed")

    ph = server.local_chemistry_solver(
        "Find the pH when [H+] = 1.0e-3 mol dm^-3", "Acids, bases and buffers"
    ) or ""
    require("pH = 3" in ph, "pH calculator failed")

    converted, changed, detected = server.normalize_burmese_text("တြက္ခ်က္ 3x + 7 = 25", "auto")
    require(changed and detected == "zawgyi" and "calculate" in converted, "Zawgyi normalisation failed")

    unicode_text, changed, detected = server.normalize_burmese_text(
        "ဓာတုညီမျှခြင်း Fe + O2 -> Fe2O3 ညှိပါ", "unicode"
    )
    require(not changed and detected == "unicode" and "chemical equation" in unicode_text, "Unicode support failed")

    stem = [
        {"title": "Newton's second law", "snippet": "Force equals mass times acceleration, F = ma.", "url": "https://example.test/physics"},
        {"title": "Local restaurant", "snippet": "Dinner menu and opening times.", "url": "https://example.test/manual"},
    ]
    routed, manual = server.split_stem_search_results(stem, "Physics")
    require(len(routed) == 1 and routed[0]["category"] == "Physics", "STEM search routing failed")
    require(len(manual) == 1, "manual-review routing failed")

    require(server.MAX_LIVE_CHATS == 8, "live-chat limit is not 8")
    require(server.WEB_SEARCH_LIMIT == 4, "search limit is not 4")
    require(server.MAX_STORAGE_BYTES == 1536 * 1024 * 1024, "storage limit is not 1.5 GB")
    require(server.STORAGE_WARNING_BYTES == 600 * 1024 * 1024, "storage warning is not 600 MB")
    require(server.MAX_UPLOAD_FILES == 3, "PDF/chat selection limit is not 3")
    require(server.MAX_UPLOAD_BATCH_BYTES == 25 * 1024 * 1024, "PDF combined limit is not 25 MB")
    require(server.device_binding_ok(), "device binding did not verify on this machine")
    require(server.computer_id_matches(server.APP_DEVICE_ID), "current app device ID did not validate")
    require(not server.computer_id_matches("CC-0000-0000-0000-0000-0000"), "random device ID was accepted")
    require(server.DEVICE_BINDING_PATH.is_file(), "primary device binding was not created")
    require(server.SECONDARY_BINDING_PATH.is_file(), "secondary device binding was not created")

    chatbot_id_a = server.generate_chatbot_id("00000000000000000000000000000001")
    chatbot_id_b = server.generate_chatbot_id("00000000000000000000000000000002")
    require(chatbot_id_a.startswith("TCB-") and server.normalize_chatbot_id(chatbot_id_a) == chatbot_id_a, "Chatbot ID format failed")
    require(chatbot_id_a != chatbot_id_b, "different local users received the same Chatbot ID")
    salt = "00" * 16
    pin_hash = server._credential_hash("123456", salt)
    require(server._credential_matches("123456", salt, pin_hash), "PIN verification failed")
    require(not server._credential_matches("654321", salt, pin_hash), "incorrect PIN was accepted")

    print("All tutor Chatbot offline tests passed.")


if __name__ == "__main__":
    main()
