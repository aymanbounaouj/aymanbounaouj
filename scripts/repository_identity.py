"""Resolve public upstream repository identity without trusting a mutable slug."""
from __future__ import annotations

import re

from live_profile import API, OWNER

FULL_NAME = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}")


def valid_name(value):
    return (isinstance(value, str) and FULL_NAME.fullmatch(value) is not None
            and value.split("/")[1] not in {".", ".."})


def valid_id(value):
    return type(value) is int and 1 <= value < 2**63


class RepositoryUnavailable(ValueError):
    """The reviewed source is no longer publicly visible."""


class IdentityMismatch(ValueError):
    """The configured public destination is no longer the reviewed repository."""


def public_identity(fetch, name, repository_id=None, *, external=False):
    """Resolve a pin by numeric ID, and require its configured URL to agree.

    A rename/transfer is safe while GitHub redirects the reviewed slug to the
    same ID. If that slug is deleted, reused, or private, fail closed rather
    than displaying a status next to an unrelated or inaccessible direct link.
    For unpinned legacy selections, require the exact reviewed canonical slug.
    """
    if not valid_name(name) or (repository_id is not None and not valid_id(repository_id)):
        raise ValueError("Invalid repository identity configuration")
    expected = fetch(f"{API}/repositories/{repository_id}") if repository_id is not None else None
    alias = fetch(f"{API}/repos/{name}")
    item = expected if repository_id is not None else alias
    if not isinstance(item, dict) or not isinstance(alias, dict):
        raise ValueError("Invalid repository identity response")
    canonical = item.get("full_name")
    if (not valid_name(canonical) or item.get("private") is not False
            or item.get("visibility") != "public"
            or alias.get("private") is not False or alias.get("visibility") != "public"
            or not valid_name(alias.get("full_name"))
            or alias["full_name"].casefold() != canonical.casefold()):
        raise RepositoryUnavailable("Expected a verified public GitHub repository")
    if repository_id is None:
        if canonical.casefold() != name.casefold():
            raise IdentityMismatch("Unpinned repository changed canonical identity")
    elif (type(item.get("id")) is not int or item["id"] != repository_id
          or type(alias.get("id")) is not int or alias["id"] != repository_id):
        raise IdentityMismatch("Repository ID mismatch")
    if external and canonical.split("/")[0].casefold() == OWNER.casefold():
        raise IdentityMismatch("Expected an external public repository")
    return item
