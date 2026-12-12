import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from ..models import (
    PlanFolder,
    PlannedExercise,
    WorkoutPlan,
    WorkoutSession,
)
from ..forms import (
    PlanFolderForm,
    PlannedExerciseEditForm,
    PlannedExerciseForm,
    WorkoutPlanForm,
)

# ─── Workout Plans ────────────────────────────────────────────────────────────

@login_required
def plan_list(request):
    base_qs = WorkoutPlan.objects.filter(user=request.user).annotate(
        exercise_count=Count('planned_exercises')
    )
    active_qs = base_qs.filter(is_active=True)

    folders = list(
        PlanFolder.objects.filter(user=request.user).prefetch_related(
            Prefetch('plans', queryset=active_qs.order_by('order'))
        )
    )
    unfoldered_plans = active_qs.filter(folder__isnull=True)

    root_nodes = sorted(
        [{'type': 'folder', 'obj': f} for f in folders]
        + [{'type': 'plan', 'obj': p} for p in unfoldered_plans],
        key=lambda n: n['obj'].order
    )

    return render(request, 'gym/plan_list.html', {
        'root_nodes': root_nodes,
        'archived_plans': base_qs.filter(is_active=False),
        'has_active_plans': active_qs.exists(),
    })


@login_required
def plan_create(request):
    form = WorkoutPlanForm(request.POST or None)
    if form.is_valid():
        plan = form.save(commit=False)
        plan.user = request.user
        last_order = WorkoutPlan.objects.filter(user=request.user).aggregate(Max('order'))['order__max']
        plan.order = (last_order or 0) + 1
        plan.save()
        messages.success(request, f'Scheda "{plan.name}" creata con successo.')
        return redirect('plan_detail', pk=plan.pk)
    return render(request, 'gym/plan_form.html', {'form': form, 'action': 'Crea'})


@login_required
def plan_detail(request, pk):
    plan = get_object_or_404(WorkoutPlan, pk=pk, user=request.user)
    planned = plan.planned_exercises.select_related('exercise').all()
    today = timezone.localdate()
    return render(request, 'gym/plan_detail.html', {
        'plan': plan,
        'planned': planned,
        # Se la sessione di oggi è già registrata il modale non deve
        # comparire e il bottone mostra lo stato "già registrato".
        'session_logged_today': WorkoutSession.objects.filter(
            user=request.user, date=today, plan_name=plan.name
        ).exists(),
        'today': today,
    })


@login_required
def plan_edit(request, pk):
    plan = get_object_or_404(WorkoutPlan, pk=pk, user=request.user)
    form = WorkoutPlanForm(request.POST or None, instance=plan)
    if form.is_valid():
        form.save()
        messages.success(request, 'Scheda aggiornata.')
        return redirect('plan_detail', pk=plan.pk)
    return render(request, 'gym/plan_form.html', {'form': form, 'action': 'Modifica', 'plan': plan})


@login_required
def plan_delete(request, pk):
    plan = get_object_or_404(WorkoutPlan, pk=pk, user=request.user)
    if request.method == 'POST':
        plan.delete()
        messages.success(request, f'Scheda "{plan.name}" eliminata.')
        return redirect('plan_list')
    return render(request, 'gym/plan_confirm_delete.html', {'plan': plan})

@login_required
def plan_list_reorder(request):
    """
    Riordina il livello radice (cartelle + schede sciolte, interleaved).
    Payload: {"order": [{"type": "plan"|"folder", "id": N}, ...]}
    Una scheda inclusa qui torna sempre "sciolta" (folder=None) — è così
    che si gestisce anche il trascinamento fuori da una cartella.
    Validazione solo di ownership: un payload parziale non è un errore
    (a differenza della vecchia implementazione, che pretendeva un match
    esatto con *tutte* le schede dell'utente comprese le archiviate — bug
    che faceva fallire ogni riordino appena esisteva una scheda archiviata,
    dato che il client invia solo le schede attive mostrate in pagina).
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    try:
        data = json.loads(request.body)
        order = data.get('order', [])
        plan_ids = [entry['id'] for entry in order if entry.get('type') == 'plan']
        folder_ids = [entry['id'] for entry in order if entry.get('type') == 'folder']
    except (json.JSONDecodeError, AttributeError, KeyError, TypeError):
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    valid_plan_ids = set(WorkoutPlan.objects.filter(user=request.user).values_list('id', flat=True))
    valid_folder_ids = set(PlanFolder.objects.filter(user=request.user).values_list('id', flat=True))
    if not set(plan_ids) <= valid_plan_ids or not set(folder_ids) <= valid_folder_ids:
        return JsonResponse({'error': 'Invalid IDs'}, status=400)

    for position, entry in enumerate(order):
        if entry.get('type') == 'plan':
            WorkoutPlan.objects.filter(pk=entry['id'], user=request.user).update(order=position, folder=None)
        elif entry.get('type') == 'folder':
            PlanFolder.objects.filter(pk=entry['id'], user=request.user).update(order=position)
    return JsonResponse({'status': 'ok'})


@login_required
def plan_folder_reorder(request, pk):
    """
    Riordina le schede dentro una cartella. Include anche il caso "sposta
    una scheda dentro questa cartella": basta includerne l'id nel payload.
    Payload: {"order": [plan_id, ...]}
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    folder = get_object_or_404(PlanFolder, pk=pk, user=request.user)
    try:
        data = json.loads(request.body)
        ordered_ids = data.get('order', [])
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    valid_ids = set(WorkoutPlan.objects.filter(user=request.user).values_list('id', flat=True))
    if not set(ordered_ids) <= valid_ids:
        return JsonResponse({'error': 'Invalid plan IDs'}, status=400)
    for position, plan_id in enumerate(ordered_ids):
        WorkoutPlan.objects.filter(pk=plan_id, user=request.user).update(order=position, folder=folder)
    return JsonResponse({'status': 'ok'})


@login_required
def plan_folder_create(request):
    if request.method == 'POST':
        form = PlanFolderForm(request.POST)
        if form.is_valid():
            folder = form.save(commit=False)
            folder.user = request.user
            last_order = PlanFolder.objects.filter(user=request.user).aggregate(Max('order'))['order__max']
            folder.order = (last_order or 0) + 1
            folder.save()
            messages.success(request, f'Cartella "{folder.name}" creata.')
        else:
            messages.error(request, 'Nome cartella non valido.')
    return redirect('plan_list')


@login_required
def plan_folder_rename(request, pk):
    folder = get_object_or_404(PlanFolder, pk=pk, user=request.user)
    if request.method == 'POST':
        form = PlanFolderForm(request.POST, instance=folder)
        if form.is_valid():
            form.save()
            messages.success(request, 'Cartella rinominata.')
        else:
            messages.error(request, 'Nome cartella non valido.')
    return redirect('plan_list')


@login_required
def plan_folder_delete(request, pk):
    folder = get_object_or_404(PlanFolder, pk=pk, user=request.user)
    if request.method == 'POST':
        name = folder.name
        folder.delete()  # SET_NULL sulle schede contenute: non vengono eliminate
        messages.success(request, f'Cartella "{name}" eliminata. Le schede al suo interno sono tornate fuori.')
    return redirect('plan_list')


# ─── Planned Exercises ────────────────────────────────────────────────────────

@login_required
def planned_exercise_add(request, plan_pk):
    plan = get_object_or_404(WorkoutPlan, pk=plan_pk, user=request.user)
    form = PlannedExerciseForm(request.POST or None)
    if form.is_valid():
        pe = form.save(commit=False)
        pe.plan = plan
        last_order = plan.planned_exercises.aggregate(Max('order'))['order__max']
        pe.order = (last_order or 0) + 1
        pe.save()
        messages.success(request, f'"{pe.exercise.name}" aggiunto alla scheda.')
        return redirect('plan_detail', pk=plan.pk)
    return render(request, 'gym/planned_exercise_form.html', {
        'form': form, 'plan': plan, 'action': 'Aggiungi'
    })


@login_required
def planned_exercise_edit(request, pk):
    """Corregge serie, ripetizioni e note di un esercizio già in scheda."""
    planned = get_object_or_404(
        PlannedExercise.objects.select_related('exercise', 'plan'),
        pk=pk, plan__user=request.user,
    )
    form = PlannedExerciseEditForm(request.POST or None, instance=planned)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'"{planned.exercise.name}" aggiornato.')
        return redirect('plan_detail', pk=planned.plan.pk)

    return render(request, 'gym/planned_exercise_form.html', {
        'form': form,
        'plan': planned.plan,
        'planned': planned,
        'action': 'Modifica',
    })


@login_required
def plan_reorder(request, pk):
    """
    Riceve via POST JSON con la nuova sequenza di ID PlannedExercise
    e aggiorna il campo order di ciascuno.
    Chiamato in AJAX dal drag & drop nel frontend.
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)
    plan = get_object_or_404(WorkoutPlan, pk=pk, user=request.user)
    try:
        data = json.loads(request.body)
        ordered_ids = data.get('order', [])
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    valid_ids = set(plan.planned_exercises.values_list('id', flat=True))
    if set(ordered_ids) != valid_ids:
        return JsonResponse({'error': 'Invalid exercise IDs'}, status=400)
    for position, pe_id in enumerate(ordered_ids):
        PlannedExercise.objects.filter(pk=pe_id, plan=plan).update(order=position)
    return JsonResponse({'status': 'ok'})
@login_required
def planned_exercise_remove(request, pk):
    pe = get_object_or_404(PlannedExercise, pk=pk, plan__user=request.user)
    plan_pk = pe.plan.pk
    if request.method == 'POST':
        pe.delete()
        messages.success(request, 'Esercizio rimosso dalla scheda.')
    return redirect('plan_detail', pk=plan_pk)
