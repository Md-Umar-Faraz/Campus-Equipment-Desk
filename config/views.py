"""Generic production error responses."""
from ipaddress import ip_address

from django.db import DatabaseError, connection
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import render
from django.views.decorators.http import require_GET


def server_error(request):
    """Render a safe error page without exposing exception details."""
    return render(request, "500.html", status=500)


@require_GET
def health_check(request):
    """Report application and database readiness without exposing details."""
    try:
        is_loopback = ip_address(request.META.get("REMOTE_ADDR", "")).is_loopback
    except ValueError:
        is_loopback = False

    if not request.is_secure() and not is_loopback:
        return HttpResponsePermanentRedirect(
            f"https://{request.get_host()}{request.get_full_path()}"
        )

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return HttpResponse("unavailable\n", status=503, content_type="text/plain")

    return HttpResponse("ok\n", content_type="text/plain")
