# Home Assistant 2026.11 calls probatio's install_as_voluptuous() on import, so
# at runtime "import voluptuous" is probatio. Tell mypy the same.
from probatio import *  # noqa: F403
