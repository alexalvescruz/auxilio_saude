from __future__ import annotations

from uuid import uuid4

from .context import clear_current_request, set_current_request


class AuditRequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.audit_request_id = uuid4().hex
        set_current_request(request)
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request.audit_request_id
            return response
        finally:
            clear_current_request()
