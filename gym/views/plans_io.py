import io

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Max
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..models import (
    Exercise,
    MuscleGroup,
    PlannedExercise,
    WorkoutPlan,
)

# ─── Import/Export Schede ─────────────────────────────────────────────────


class PlanImportError(ValueError):
    """Riga del CSV non valida: il messaggio è già pronto per l'utente."""


def parse_plan_exercise_row(row, line_no):
    """
    Converte una riga CSV di esercizio nei valori tipizzati per PlannedExercise.

    Funzione pura (nessun accesso al DB): solleva PlanImportError se la riga non
    è valida. `line_no` è l'indice 1-based tra le sole righe esercizio; nei
    messaggi diventa line_no+2 per via di piano + intestazioni.
    """
    if len(row) < 4:
        raise PlanImportError(f'Riga {line_no + 2} non valida: dati insufficienti.')
    try:
        target_sets = int(row[2])
        target_reps = int(row[3])
    except ValueError:
        raise PlanImportError(
            f'Riga {line_no + 2}: serie e ripetizioni devono essere numeri interi.'
        )
    # Colonna ordine opzionale: se assente o non numerica si usa la posizione.
    order = int(row[4]) if len(row) > 4 and row[4].strip().isdigit() else line_no
    notes = row[5].strip() if len(row) > 5 else ''
    # Colonna corpo_libero opzionale (assente nei CSV esportati prima di questa
    # funzionalità): in sua assenza l'esercizio è "con pesi", come da default.
    is_bodyweight = (
        row[6].strip().lower() in ('si', 'sì', 'yes', 'true', '1')
        if len(row) > 6 else False
    )
    return {
        'name': row[0].strip(),
        'muscle_group': row[1].strip(),
        'target_sets': target_sets,
        'target_reps': target_reps,
        'order': order,
        'notes': notes,
        'is_bodyweight': is_bodyweight,
    }


@login_required
def plan_export(request, pk):
    """Esporta una scheda come CSV."""
    import csv
    plan = get_object_or_404(WorkoutPlan, pk=pk, user=request.user)
    planned = plan.planned_exercises.select_related('exercise').order_by('order')

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="gymit_{plan.name}.csv"'
    response.write('\ufeff')  # BOM per compatibilità Excel

    writer = csv.writer(response)
    writer.writerow(['piano', plan.name, plan.description or ''])
    writer.writerow(['esercizio', 'gruppo_muscolare', 'serie', 'ripetizioni', 'ordine', 'note', 'corpo_libero'])
    for pe in planned:
        writer.writerow([
            pe.exercise.name,
            pe.exercise.muscle_group,
            pe.target_sets,
            pe.target_reps,
            pe.order,
            pe.notes or '',
            'si' if pe.exercise.is_bodyweight else 'no',
        ])
    return response


@login_required
def plan_import(request):
    """Importa una scheda da CSV."""
    import csv

    if request.method != 'POST':
        return render(request, 'gym/plan_import.html')

    csv_file = request.FILES.get('csv_file')
    if not csv_file:
        messages.error(request, 'Nessun file selezionato.')
        return render(request, 'gym/plan_import.html')

    if not csv_file.name.endswith('.csv'):
        messages.error(request, 'Il file deve essere in formato CSV.')
        return render(request, 'gym/plan_import.html')

    try:
        content = csv_file.read().decode('utf-8-sig')  # utf-8-sig gestisce il BOM
        reader = csv.reader(io.StringIO(content))
        rows = list(reader)

        if len(rows) < 2:
            messages.error(request, 'Il file CSV è vuoto o non valido.')
            return render(request, 'gym/plan_import.html')

        # Prima riga: piano, nome, descrizione
        first_row = rows[0]
        if len(first_row) < 2 or first_row[0] != 'piano':
            messages.error(request, 'Formato CSV non valido. Usa un file esportato da GymIt.')
            return render(request, 'gym/plan_import.html')

        plan_name = first_row[1].strip()
        plan_description = first_row[2].strip() if len(first_row) > 2 else ''

        # Seconda riga: intestazioni — salta
        # Righe successive: esercizi
        exercise_rows = rows[2:]
        if not exercise_rows:
            messages.error(request, 'La scheda non contiene esercizi.')
            return render(request, 'gym/plan_import.html')

        # Crea la scheda
        last_order = WorkoutPlan.objects.filter(user=request.user).aggregate(Max('order'))['order__max']
        plan = WorkoutPlan.objects.create(
            user=request.user,
            name=plan_name,
            description=plan_description,
            order=(last_order or 0) + 1,
        )

        created_exercises = []
        for i, row in enumerate(exercise_rows, start=1):
            try:
                parsed = parse_plan_exercise_row(row, i)
            except PlanImportError as e:
                plan.delete()
                messages.error(request, str(e))
                return render(request, 'gym/plan_import.html')

            # Crea l'esercizio se non esiste
            exercise, was_created = Exercise.objects.get_or_create(
                name=parsed['name'],
                defaults={
                    'muscle_group': parsed['muscle_group'] or MuscleGroup.FULL_BODY,
                    'is_bodyweight': parsed['is_bodyweight'],
                }
            )
            if was_created:
                created_exercises.append(parsed['name'])

            PlannedExercise.objects.create(
                plan=plan,
                exercise=exercise,
                target_sets=parsed['target_sets'],
                target_reps=parsed['target_reps'],
                order=parsed['order'],
                notes=parsed['notes'],
            )

        msg = f'Scheda "{plan_name}" importata con successo.'
        if created_exercises:
            msg += f' Esercizi creati automaticamente: {", ".join(created_exercises)}.'
        messages.success(request, msg)
        return redirect('plan_detail', pk=plan.pk)

    except Exception as e:
        messages.error(request, f'Errore durante l\'importazione: {str(e)}')
        return render(request, 'gym/plan_import.html')
