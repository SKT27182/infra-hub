"""Shared admin UI access metadata for service info responses."""

from app.schemas import AdminAccess


def admin_access_block(
    *,
    url: str,
    instructions: list[str],
    login: dict[str, str] | None = None,
    api_key_required: bool = False,
) -> AdminAccess:
    """Build a consistent admin_access payload for service info responses."""
    return AdminAccess(
        url=url,
        instructions=instructions,
        api_key_required=api_key_required,
        login=login,
    )
