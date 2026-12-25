"""HTTP errors shared by more than one route, each with its own fixed ``detail`` shape."""

from __future__ import annotations

from fastapi import HTTPException, Request, status

CLIENT_HEADER = "x-chisa-client"


def coded_error(status_code: int, code: str) -> HTTPException:
    """An error clients branch on: ``detail`` is ``{"code": ...}``."""
    return HTTPException(status_code=status_code, detail={"code": code})


def access_denied() -> HTTPException:
    """A refusal that gives no reason: ``detail`` is a plain string."""
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")


def not_found() -> HTTPException:
    """A missing or hidden resource: ``detail`` is a plain string."""
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def require_client_header(request: Request) -> None:
    """Cross-site forms cannot set a custom header, so requiring one blocks CSRF."""
    if request.headers.get(CLIENT_HEADER) != "web":
        raise access_denied()
