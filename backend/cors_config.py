DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def get_cors_origins(configured_origins: str) -> list[str]:
    """Return local development origins plus comma-separated deployed origins."""
    origins = list(DEFAULT_CORS_ORIGINS)
    for origin in configured_origins.split(","):
        normalized = origin.strip()
        if normalized and normalized not in origins:
            origins.append(normalized)
    return origins
