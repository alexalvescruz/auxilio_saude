from apps.core.services.system_parameters import get_timeout_inatividade_minutos


class SessionInactivityTimeoutMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            timeout_minutos = get_timeout_inatividade_minutos()
            if timeout_minutos > 0:
                request.session.set_expiry(timeout_minutos * 60)
        return self.get_response(request)
