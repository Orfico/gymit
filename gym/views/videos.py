from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from ..forms import ExerciseVideoForm
from ..models import (
    Exercise,
    UserPreferences,
)

# ─── Video tutorial degli esercizi (solo admin) ───────────────────────────────

def _require_video_admin(request):
    """
    Il controllo che conta: nascondere il form nel template è cosmetica, qui
    si rifiuta davvero chi non è staff.
    """
    if not request.user.is_staff:
        raise PermissionDenied('Solo gli amministratori possono gestire i video.')


@login_required
def exercise_video_set(request, pk):
    """Associa (o sostituisce) il video tutorial di un esercizio."""
    exercise = get_object_or_404(Exercise, pk=pk)
    _require_video_admin(request)

    if request.method != 'POST':
        return redirect('exercise_progress', exercise_id=exercise.pk)

    form = ExerciseVideoForm(request.POST)
    if form.is_valid():
        exercise.youtube_video_id = form.video_id
        exercise.video_added_by = request.user
        exercise.video_added_at = timezone.now()
        exercise.save(update_fields=[
            'youtube_video_id', 'video_added_by', 'video_added_at',
        ])
        messages.success(request, 'Video associato all\'esercizio.')
    else:
        for error in form.errors.get('url', []):
            messages.error(request, error)

    return redirect('exercise_progress', exercise_id=exercise.pk)


@login_required
def exercise_video_remove(request, pk):
    """Rimuove il video tutorial, lasciando intatto il resto dell'esercizio."""
    exercise = get_object_or_404(Exercise, pk=pk)
    _require_video_admin(request)

    if request.method == 'POST':
        exercise.youtube_video_id = None
        exercise.video_added_by = None
        exercise.video_added_at = None
        exercise.save(update_fields=[
            'youtube_video_id', 'video_added_by', 'video_added_at',
        ])
        messages.success(request, 'Video rimosso.')

    return redirect('exercise_progress', exercise_id=exercise.pk)



@login_required
def toggle_video_admin(request):
    """
    Accende o spegne gli strumenti di gestione video per l'admin che li usa.

    Cambia solo cosa vede chi ha già i permessi: non concede né revoca nulla,
    e chi non è staff non ha motivo di toccarla.
    """
    if not request.user.is_staff:
        raise PermissionDenied('Impostazione riservata agli amministratori.')

    if request.method == 'POST':
        preferences, _ = UserPreferences.objects.get_or_create(user=request.user)
        preferences.show_video_admin = 'show_video_admin' in request.POST
        preferences.save(update_fields=['show_video_admin'])
        messages.success(
            request,
            'Strumenti video mostrati.' if preferences.show_video_admin
            else 'Strumenti video nascosti: vedi le schede come tutti gli altri.'
        )

    # `next` arriva dal client: si accetta solo se punta a questo sito.
    destination = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(
        destination, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        destination = reverse('dashboard')
    return redirect(destination)
