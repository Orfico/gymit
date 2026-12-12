import json
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from ..forms import ExerciseLogForm
from ..models import (
    Exercise,
    ExerciseLog,
    PlannedExercise,
)

# ─── Exercise Logs ────────────────────────────────────────────────────────────

@login_required
def log_create(request):
    """
    Registra una nuova sessione. Ogni submit crea un nuovo ExerciseLog —
    mai sovrascrive. Il 1RM viene calcolato automaticamente nel model.save().
    """
    # Precompila l'esercizio se passato come query param (da dashboard)
    initial = {}
    exercise_id = request.GET.get('exercise')
    plan_id = request.GET.get('plan')
    if exercise_id:
        initial['exercise'] = exercise_id
    initial['date'] = date.today()

    # Pre-compila serie/ripetizioni dai target della scheda
    if exercise_id and plan_id and request.GET.get('from') == 'plan':
        try:
            pe = PlannedExercise.objects.get(
                plan_id=plan_id, exercise_id=exercise_id, plan__user=request.user
            )
            initial['sets'] = pe.target_sets
            initial['reps'] = pe.target_reps
        except PlannedExercise.DoesNotExist:
            pass

    form = ExerciseLogForm(request.POST or None, user=request.user, initial=initial)
    if form.is_valid():
        log = form.save(commit=False)
        log.user = request.user
        log.save()
        if log.one_rm is not None:
            messages.success(request, f'Log salvato — 1RM teorico: {log.one_rm} kg')
        else:
            messages.success(request, 'Log salvato.')
        from_page = request.POST.get('from')
        plan_pk = request.POST.get('plan')
        if from_page == 'plan' and plan_pk:
            return redirect('plan_detail', pk=plan_pk)
        return redirect('exercise_progress', exercise_id=log.exercise.pk)
    bodyweight_map = json.dumps({ex.pk: ex.is_bodyweight for ex in Exercise.objects.all()})
    return render(request, 'gym/log_form.html', {'form': form, 'bodyweight_map': bodyweight_map})

@login_required
def log_edit(request, pk):
    log = get_object_or_404(ExerciseLog, pk=pk, user=request.user)
    form = ExerciseLogForm(request.POST or None, instance=log, user=request.user)
    if form.is_valid():
        form.save()
        if log.one_rm is not None:
            messages.success(request, f'Log aggiornato — 1RM: {log.one_rm} kg')
        else:
            messages.success(request, 'Log aggiornato.')
        return redirect('exercise_progress', exercise_id=log.exercise.pk)
    bodyweight_map = json.dumps({ex.pk: ex.is_bodyweight for ex in Exercise.objects.all()})
    return render(request, 'gym/log_form.html', {
        'form': form,
        'editing': True,
        'log': log,
        'bodyweight_map': bodyweight_map,
    })


@login_required
def log_delete(request, pk):
    log = get_object_or_404(ExerciseLog, pk=pk, user=request.user)
    exercise_id = log.exercise.pk
    if request.method == 'POST':
        log.delete()
        messages.success(request, 'Log eliminato.')
    return redirect('exercise_progress', exercise_id=exercise_id)
