"""Use only the existing synthetic ROOT writer for runtime error fixtures."""

from tests.s01.conftest import root_factory  # noqa: F401
from tests.s06.conftest import spec  # noqa: F401
