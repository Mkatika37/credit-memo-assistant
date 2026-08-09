"""
Shared pytest setup, loaded before any test module in this directory.

Phase 14 Part 3 (API-key auth): POST /memo and POST /policy-impact now
require a valid X-API-Key header. This sets a known API_KEY in the
environment so every test that needs to authenticate can do so
deterministically, independent of whatever real .env a developer has
locally -- tests never rely on (or need) a real secret.
"""

import os

TEST_API_KEY = "test-api-key-do-not-use-in-production"
os.environ["API_KEY"] = TEST_API_KEY

AUTH_HEADERS = {"X-API-Key": TEST_API_KEY}
