import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cors_config import DEFAULT_CORS_ORIGINS, get_cors_origins


def test_adds_comma_separated_deployed_origins_and_keeps_local_defaults():
    origins = get_cors_origins(
        " https://super-credit-analyst-ui.onrender.com, https://review.example "
    )

    assert origins == [
        *DEFAULT_CORS_ORIGINS,
        "https://super-credit-analyst-ui.onrender.com",
        "https://review.example",
    ]


def test_ignores_empty_and_duplicate_origins():
    origins = get_cors_origins(
        "http://localhost:5173,, https://super-credit-analyst-ui.onrender.com"
    )

    assert origins == [
        *DEFAULT_CORS_ORIGINS,
        "https://super-credit-analyst-ui.onrender.com",
    ]
