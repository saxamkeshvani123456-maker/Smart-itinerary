from collections.abc import Iterator

import pytest
from db_sandbox import Sandbox, configured_url, sandbox


@pytest.fixture
def database_sandbox() -> Iterator[Sandbox]:
    value = configured_url()
    if not value:
        pytest.skip("MANUAL_IMAGES_TEST_URL must point to a dedicated PostgreSQL test database")
    with sandbox(value) as isolated:
        yield isolated
