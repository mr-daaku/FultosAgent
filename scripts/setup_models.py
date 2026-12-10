"""Test configured OpenAI-compatible providers and fill verified model roles."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fultos.core import provider_checks, providers  # noqa: E402


def test_profile(name: str, override: str | None, *, probe_only: bool) -> bool:
    profile = provider_checks.profile_for(name, providers.read_document(), override or "")
    check = provider_checks.probe(name, profile)
    if (catalog := check.catalog) is None:
        print(f"{name}: {check.issue}")
        return False
    if not probe_only:
        provider_checks.save(check)
    roles = ", ".join(f"{role}={value.ms:.0f} ms" for role, value in catalog.roles.items())
    print(f"{name}: {len(catalog.ids)} listed, {roles or 'no verified roles'}")
    return bool(catalog.roles)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", default="nvidia")
    parser.add_argument("--base-url")
    parser.add_argument("--all", action="store_true", help="Test all configured providers")
    parser.add_argument("--probe-only", action="store_true", help="Measure without saving routes")
    options = parser.parse_args()
    names = [options.provider]
    if options.all:
        names = provider_checks.configured_names(providers.read_document())
    if not names:
        print("Add a provider in Settings > Models first.")
        return 1
    success = True
    for name in names:
        try:
            override = None if options.all else options.base_url
            success &= test_profile(name, override, probe_only=options.probe_only)
        except Exception as exc:  # noqa: BLE001 — provider responses may contain credentials
            print(f"{name}: {type(exc).__name__}. Check URL and key in Settings > Models.")
            success = False
    return int(not success)


if __name__ == "__main__":
    raise SystemExit(main())
