"""Utility condivise tra le viste del package."""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import JsonResponse


def json_error(message, status=400):
    """Risposta JSON d'errore uniforme per gli endpoint AJAX."""
    return JsonResponse({'error': message}, status=status)


def video_admin_required(view):
    """
    Richiede privilegi di staff: la gestione dei video è riservata agli
    amministratori. Nascondere i controlli nel template è solo cosmetica,
    qui si rifiuta davvero chi non è staff.
    """
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied('Solo gli amministratori possono gestire i video.')
        return view(request, *args, **kwargs)

    return wrapper


def post_only_json(view):
    """
    Consente solo richieste POST su un endpoint AJAX.

    Su altri metodi risponde con un 405 in JSON — coerente col resto delle
    risposte di questi endpoint — invece della pagina HTML di default di
    Django che restituirebbe `require_POST`.
    """
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.method != 'POST':
            return json_error('Method not allowed', status=405)
        return view(request, *args, **kwargs)

    return wrapper
