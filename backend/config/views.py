from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


@never_cache
@require_safe
def health(request):
    """Liveness only: no database, provider requests or private configuration."""
    return JsonResponse({"status": "ok"})
