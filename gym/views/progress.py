import json
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Max
from django.shortcuts import get_object_or_404, render

from ..models import (
    Exercise,
    ExerciseLog,
    TrainingLevel,
    shows_video_admin,
)
from ..strength_standards import (
    DEDUCTION_PAIRS,
    PAIRED_DUMBBELL,
    compute_benchmark,
    dumbbell_mode_from_ratio,
    highest_level_reached,
)

# ─── Progress ─────────────────────────────────────────────────────────────────

def _resolve_dumbbell_mode(user, profile, standard_key):
    """
    Se il carico registrato negli esercizi a due manubri è quello di un
    manubrio o la somma dei due. Restituisce (modalità, origine).

    Origine: 'setting' (scelta esplicita nel profilo), 'deduced' (dai log) o
    'default' (nessun dato: si assume un manubrio, la convenzione di palestra
    e quella delle tabelle).

    Deduzione: il rapporto tra il miglior 1RM coi manubri e quello del
    bilanciere corrispondente cade in due fasce ben separate a seconda della
    convenzione. Vale solo per gli esercizi con fasce nette (DEDUCTION_PAIRS);
    per gli altri si segue ciò che emerge dagli esercizi affidabili, a
    maggioranza, perché chi registra la somma lo fa di solito ovunque.
    """
    if profile.dumbbell_weight_mode != 'auto':
        return profile.dumbbell_weight_mode, 'setting'

    pair_keys = set(DEDUCTION_PAIRS) | {barbell for barbell, _ in DEDUCTION_PAIRS.values()}
    best_by_key = {
        row['exercise__standard_key']: float(row['best'])
        for row in (
            ExerciseLog.objects
            .filter(user=user, exercise__standard_key__in=pair_keys, one_rm__isnull=False)
            .order_by()
            .values('exercise__standard_key')
            .annotate(best=Max('one_rm'))
        )
    }

    verdicts = {}
    for dumbbell_key, (barbell_key, _) in DEDUCTION_PAIRS.items():
        dumbbell_best = best_by_key.get(dumbbell_key)
        barbell_best = best_by_key.get(barbell_key)
        if dumbbell_best and barbell_best:
            verdicts[dumbbell_key] = dumbbell_mode_from_ratio(
                dumbbell_key, dumbbell_best / barbell_best
            )

    if standard_key in verdicts:
        return verdicts[standard_key], 'deduced'
    if verdicts and standard_key not in DEDUCTION_PAIRS:
        totals = sum(1 for mode in verdicts.values() if mode == 'total')
        mode = 'total' if totals * 2 > len(verdicts) else 'per_dumbbell'
        return mode, 'deduced'
    return 'per_dumbbell', 'default'


def _benchmark_context(user, exercise, best_one_rm):
    """
    Confronto tra il miglior 1RM dell'utente e lo strength standard.

    Calcolo a runtime: non tocca ExerciseLog, quindi cambiare peso o livello
    nel profilo ricalcola subito anche lo storico.
    """
    has_standard = bool(exercise.standard_key)
    # getattr con default: chi esisteva prima del profilo non ha la riga.
    profile = getattr(user, 'userprofile', None)
    has_data = bool(profile and profile.has_benchmark_data)

    context = {
        'has_standard': has_standard,
        'profile_incomplete': has_standard and not has_data,
        'benchmark_data': None,
    }
    if not (has_standard and has_data):
        return context

    benchmark_1rm = compute_benchmark(
        exercise.standard_key, profile.body_weight, profile.sex,
        profile.training_level, profile.age,
    )
    if benchmark_1rm is None:
        # Chiave sconosciuta nel dizionario: meglio nessun riquadro che uno vuoto.
        context['has_standard'] = False
        return context

    data = {
        'benchmark_1rm': benchmark_1rm,
        'percentage': None,
        'bar_width': 0,
        'bar_class': 'bg-secondary',
        'training_level_display': profile.get_training_level_display(),
        'current_level': None,
        'current_level_display': None,
        'profile_complete': True,
        'dumbbell': None,
    }

    # Le tabelle dei manubri sono per singolo manubrio: se l'utente registra la
    # somma dei due si dimezza il suo 1RM prima del confronto.
    if exercise.standard_key in PAIRED_DUMBBELL:
        mode, source = _resolve_dumbbell_mode(user, profile, exercise.standard_key)
        data['dumbbell'] = {'mode': mode, 'source': source}
    else:
        mode = None

    # best_one_rm è un Decimal (Max su DecimalField), benchmark_1rm un float.
    if best_one_rm:
        actual_1rm = float(best_one_rm)
        if mode == 'total':
            actual_1rm = round(actual_1rm / 2, 1)
            data['dumbbell']['per_dumbbell_one_rm'] = actual_1rm
        percentage = round(actual_1rm / benchmark_1rm * 100)
        data['percentage'] = percentage
        data['bar_width'] = min(percentage, 100)
        if percentage >= 100:
            data['bar_class'] = 'bg-success'
        elif percentage >= 80:
            data['bar_class'] = 'bg-info'
        elif percentage >= 60:
            data['bar_class'] = 'bg-warning'

        level = highest_level_reached(
            exercise.standard_key, profile.body_weight, profile.sex,
            actual_1rm, profile.age,
        )
        if level:
            data['current_level'] = level
            data['current_level_display'] = TrainingLevel(level).label

    context['benchmark_data'] = data
    return context


@login_required
def exercise_progress(request, exercise_id):
    """
    Visualizza lo storico del 1RM per un esercizio con filtro temporale.
    Il best 1RM è sempre calcolato sull'intero storico (all-time).
    Default: tutto lo storico.
    """
    exercise = get_object_or_404(Exercise, pk=exercise_id)

    # Tutti i log — usati per best all-time e conteggio totale
    all_logs = (
        ExerciseLog.objects
        .filter(user=request.user, exercise=exercise)
        .order_by('date', 'id')
    )

    if not all_logs.exists():
        messages.info(request, f'Nessun log trovato per "{exercise.name}".')

    best = all_logs.aggregate(best_one_rm=Max('one_rm'))['best_one_rm']
    best_reps = all_logs.aggregate(best_reps=Max('reps'))['best_reps']
    total_log_count = all_logs.count()

    # ── Filtro temporale ──────────────────────────────────────────
    PERIODS = {'3m': 90, '6m': 180, '1y': 365, 'all': None}
    period = request.GET.get('period', 'all')
    if period not in PERIODS:
        period = 'all'

    days = PERIODS[period]
    if days is not None:
        cutoff = date.today() - timedelta(days=days)
        logs = all_logs.filter(date__gte=cutoff)
    else:
        logs = all_logs

    # Dati per Chart.js
    chart_data = list(logs.values('date', 'one_rm', 'weight', 'reps', 'sets'))
    for entry in chart_data:
        entry['date'] = entry['date'].strftime('%d/%m/%Y')
        entry['one_rm'] = round(float(entry['one_rm']), 2) if entry['one_rm'] is not None else None
        entry['weight'] = round(float(entry['weight']), 2) if entry['weight'] is not None else None

    PERIOD_LABELS = {
        '3m':  '3 mesi',
        '6m':  '6 mesi',
        '1y':  '1 anno',
        'all': 'Tutto',
    }
    return render(request, 'gym/progress.html', {
        **_benchmark_context(request.user, exercise, best),
        # Solo agli admin, e solo se hanno scelto di vederli: è una
        # preferenza di visualizzazione, il permesso resta verificato lato
        # server nelle viste che scrivono.
        'can_manage_video': shows_video_admin(request.user),
        # La matita accanto al nome: nasconderla non basta, exercise_edit
        # ricontrolla comunque il permesso.
        'can_manage_exercise': exercise.can_be_managed_by(request.user),
        'exercise': exercise,
        'logs': logs.order_by('-date', '-id'),
        'best_one_rm': best,
        'best_reps': best_reps,
        'chart_data': json.dumps(chart_data),
        'log_count': logs.count(),
        'total_log_count': total_log_count,
        'period': period,
        'period_label': PERIOD_LABELS[period],
        'periods': list(PERIOD_LABELS.items()),
    })



@login_required
def progress_overview(request):
    """
    Panoramica di tutti gli esercizi loggati dall'utente,
    con il miglior 1RM per ciascuno.
    """
    exercise_ids = (
    ExerciseLog.objects
    .filter(user=request.user)
    .order_by('exercise_id')   # annulla l'ordinamento default prima del distinct
    .values_list('exercise_id', flat=True)
    .distinct()
)
    exercises_with_best = []
    for ex_id in exercise_ids:
        exercise = Exercise.objects.get(pk=ex_id)
        best = ExerciseLog.objects.filter(
            user=request.user, exercise=exercise
        ).aggregate(best=Max('one_rm'))['best']
        best_reps = ExerciseLog.objects.filter(
            user=request.user, exercise=exercise
        ).aggregate(best=Max('reps'))['best']
        last_log = ExerciseLog.objects.filter(
            user=request.user, exercise=exercise
        ).order_by('-date', '-id').first()
        exercises_with_best.append({
            'exercise': exercise,
            'best_one_rm': best,
            'best_reps': best_reps,
            'last_log': last_log,
        })

    exercises_with_best.sort(key=lambda x: x['exercise'].muscle_group)

    return render(request, 'gym/progress_overview.html', {
        'exercises': exercises_with_best,
    })
