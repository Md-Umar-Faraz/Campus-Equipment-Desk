"""Generic production error responses."""
from django.db import DatabaseError, connection
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET


def server_error(request):
    """Render a safe error page without exposing exception details."""
    return render(request, "500.html", status=500)


@require_GET
def health_check(request):
    """Report application and database readiness without exposing details."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return HttpResponse("unavailable\n", status=503, content_type="text/plain")

    return HttpResponse("ok\n", content_type="text/plain")
