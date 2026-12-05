"""Generic production error responses."""
from django.shortcuts import render


def server_error(request):
    """Render a safe error page without exposing exception details."""
    return render(request, "500.html", status=500)
