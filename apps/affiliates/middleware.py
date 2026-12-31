from django.conf import settings

from .services import COOKIE, record_click


class ReferralMiddleware:
    """?ref=CODE sur n'importe quelle page : mémorise le lien (cookie signé) et compte le clic."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        code = request.GET.get("ref", "")
        if request.method != "GET" or not code or len(code) > 32 or response.status_code >= 400:
            return response
        from .models import Affiliate
        affiliate = Affiliate.objects.filter(code=code, is_active=True).first()
        if affiliate and affiliate.user_id != getattr(request.user, "pk", None):
            if request.get_signed_cookie(COOKIE, default=None) != code:   # un rechargement ne compte pas deux fois
                record_click(affiliate)
            response.set_signed_cookie(COOKIE, code, max_age=settings.AFFILIATE_COOKIE_DAYS * 86400, httponly=True,
                                       secure=request.is_secure(), samesite="Lax")
        return response
