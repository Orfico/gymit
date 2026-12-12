import json
from collections import defaultdict
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from ..models import (
    ExerciseLog,
    MuscleGroup,
    WorkoutPlan,
    WorkoutSession,
)

# ─── Dashboard ────────────────────────────────────────────────────────────────

@login_required
def dashboard(request):
    """Dashboard aggregata per gruppo muscolare con sparkline 1RM."""
    # Tutti i log dell'utente in ordine cronologico per esercizio.
    # order_by esplicito: il default del modello è per data desc e
    # creerebbe liste invertite nel defaultdict.
    all_logs = (
        ExerciseLog.objects
        .filter(user=request.user)
        .select_related('exercise')
        .order_by('exercise_id', 'date', 'id')
    )

    # Raggruppa log per esercizio (mantiene l'ordine cronologico)
    exercise_logs = defaultdict(list)
    for log in all_logs:
        exercise_logs[log.exercise].append(log)

    # Aggrega per gruppo muscolare, escludendo esercizi con <2 log e quelli
    # a corpo libero (niente 1RM da tracciare per loro)
    mg_exercises = defaultdict(list)
    for exercise, logs in exercise_logs.items():
        if len(logs) < 2 or exercise.is_bodyweight:
            continue
        first_1rm = float(logs[0].one_rm)
        last_1rm = float(logs[-1].one_rm)
        variation_pct = round(
            ((last_1rm - first_1rm) / first_1rm * 100) if first_1rm else 0.0, 1
        )
        chart_data = json.dumps([
            {'date': log.date.strftime('%d/%m'), 'one_rm': float(log.one_rm)}
            for log in logs
        ])
        mg_exercises[exercise.muscle_group].append({
            'exercise': exercise,
            'last_one_rm': last_1rm,
            'variation_pct': variation_pct,
            'chart_data': chart_data,
            'log_count': len(logs),
        })

    mg_display = dict(MuscleGroup.choices)
    muscle_groups = []
    for mg_key, exercises in mg_exercises.items():
        exercises.sort(key=lambda x: x['last_one_rm'], reverse=True)
        avg_variation = round(
            sum(e['variation_pct'] for e in exercises) / len(exercises), 1
        )
        muscle_groups.append({
            'name': mg_display.get(mg_key, mg_key),
            'key': mg_key,
            'avg_variation': avg_variation,
            'exercises': exercises,
            'total_logs': sum(e['log_count'] for e in exercises),
        })

    muscle_groups.sort(key=lambda x: x['total_logs'], reverse=True)

    # Allenamenti (non log di esercizi) nella finestra di 30 giorni che
    # finisce oggi: 29 giorni indietro più oggi.
    window_start = timezone.localdate() - timedelta(days=29)
    workouts_last_30_days = WorkoutSession.objects.filter(
        user=request.user, date__gte=window_start
    ).count()
    active_plans_count = WorkoutPlan.objects.filter(user=request.user, is_active=True).count()

    hour = timezone.localtime().hour
    if hour < 6:
        greeting = 'Buonanotte'
    elif hour < 12:
        greeting = 'Buongiorno'
    elif hour < 18:
        greeting = 'Buon pomeriggio'
    else:
        greeting = 'Buonasera'

    return render(request, 'gym/dashboard.html', {
        'muscle_groups': muscle_groups,
        'workouts_last_30_days': workouts_last_30_days,
        'exercises_tracked': len(exercise_logs),
        'active_plans_count': active_plans_count,
        'greeting': greeting,
    })
