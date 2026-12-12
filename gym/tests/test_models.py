from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.db.utils import IntegrityError
from django.test import TestCase

from gym.models import (
    Exercise,
    ExerciseLog,
    MuscleGroup,
    PlanFolder,
    PlannedExercise,
    WorkoutPlan,
    WorkoutSession,
)


class ExerciseLogOneRmTest(TestCase):
    """
    Verifica il calcolo del massimale teorico (formula Epley).
    Epley: 1RM = weight × (1 + reps / 30)
    """

    def setUp(self):
        self.user = User.objects.create_user('testuser', password='testpass')
        self.exercise = Exercise.objects.create(
            name='Panca Piana',
            muscle_group=MuscleGroup.CHEST,
        )

    def _make_log(self, weight, reps, sets=3):
        return ExerciseLog.objects.create(
            user=self.user,
            exercise=self.exercise,
            date=date.today(),
            sets=sets,
            reps=reps,
            weight=Decimal(str(weight)),
        )

    def test_epley_formula_standard(self):
        """100 kg × 10 reps → 1RM = 100 × (1 + 10/30) = 133.33"""
        log = self._make_log(weight=100, reps=10)
        self.assertAlmostEqual(float(log.one_rm), 133.33, places=1)

    def test_epley_single_rep(self):
        """1 ripetizione → il 1RM è il peso stesso."""
        log = self._make_log(weight=120, reps=1)
        self.assertEqual(float(log.one_rm), 120.0)

    def test_epley_5_reps(self):
        """80 kg × 5 reps → 1RM = 80 × (1 + 5/30) = 93.33"""
        log = self._make_log(weight=80, reps=5)
        self.assertAlmostEqual(float(log.one_rm), 93.33, places=1)

    def test_one_rm_auto_calculated_on_save(self):
        """Il campo one_rm viene popolato automaticamente al salvataggio."""
        log = self._make_log(weight=60, reps=12)
        self.assertIsNotNone(log.one_rm)
        self.assertGreater(float(log.one_rm), float(log.weight))

    def test_one_rm_not_editable(self):
        """Modifica diretta di one_rm deve essere sovrascritta al salvataggio."""
        log = self._make_log(weight=100, reps=10)
        log.one_rm = Decimal('999')
        log.save()
        log.refresh_from_db()
        self.assertNotEqual(float(log.one_rm), 999)

    def test_historic_immutability(self):
        """
        Ogni aggiornamento del carico crea un nuovo record,
        non sovrascrive quello precedente.
        """
        self._make_log(weight=80, reps=8)
        self._make_log(weight=85, reps=8)
        self._make_log(weight=90, reps=8)

        logs = ExerciseLog.objects.filter(user=self.user, exercise=self.exercise)
        self.assertEqual(logs.count(), 3)

        weights = list(logs.order_by('id').values_list('weight', flat=True))
        self.assertEqual([float(w) for w in weights], [80.0, 85.0, 90.0])

    def test_epley_static_method(self):
        """Test del metodo statico epley direttamente."""
        self.assertAlmostEqual(ExerciseLog.epley(100, 10), 133.33, places=1)
        self.assertEqual(ExerciseLog.epley(120, 1), 120.0)
        self.assertAlmostEqual(ExerciseLog.epley(60, 15), 90.0, places=1)


class BodyweightExerciseLogTest(TestCase):
    """Gli esercizi a corpo libero non hanno carico né 1RM."""

    def setUp(self):
        self.user = User.objects.create_user('bwuser', password='testpass')
        self.exercise = Exercise.objects.create(
            name='Trazioni',
            muscle_group=MuscleGroup.BACK,
            is_bodyweight=True,
        )

    def test_default_is_bodyweight_false(self):
        """Gli esercizi esistenti/nuovi restano 'con pesi' per default."""
        weighted = Exercise.objects.create(name='Panca Bilanciere', muscle_group=MuscleGroup.CHEST)
        self.assertFalse(weighted.is_bodyweight)

    def test_weight_and_one_rm_stay_none(self):
        log = ExerciseLog.objects.create(
            user=self.user, exercise=self.exercise,
            date=date.today(), sets=3, reps=10,
        )
        self.assertIsNone(log.weight)
        self.assertIsNone(log.one_rm)

    def test_submitted_weight_is_ignored(self):
        """Anche se arriva un carico residuo, viene forzato a None al salvataggio."""
        log = ExerciseLog.objects.create(
            user=self.user, exercise=self.exercise,
            date=date.today(), sets=3, reps=10,
            weight=Decimal('50'),
        )
        self.assertIsNone(log.weight)
        self.assertIsNone(log.one_rm)

    def test_str_without_weight(self):
        log = ExerciseLog.objects.create(
            user=self.user, exercise=self.exercise,
            date=date.today(), sets=3, reps=10,
        )
        self.assertIn('Trazioni', str(log))
        self.assertIn('3x10', str(log))


class WorkoutPlanTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('planuser', password='testpass')

    def test_plan_creation(self):
        plan = WorkoutPlan.objects.create(
            user=self.user,
            name='Push Pull Legs',
        )
        self.assertEqual(str(plan), 'Push Pull Legs (planuser)')
        self.assertTrue(plan.is_active)

    def test_planned_exercise_str(self):
        exercise = Exercise.objects.create(name='Squat', muscle_group=MuscleGroup.LEGS)
        plan = WorkoutPlan.objects.create(user=self.user, name='Scheda A')
        pe = PlannedExercise.objects.create(
            plan=plan, exercise=exercise, target_sets=4, target_reps=8
        )
        self.assertIn('Squat', str(pe))
        self.assertIn('4x8', str(pe))


class PlanFolderTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('folderuser', password='testpass')

    def test_folder_creation(self):
        folder = PlanFolder.objects.create(user=self.user, name='Forza')
        self.assertEqual(str(folder), 'Forza (folderuser)')

    def test_plan_folder_defaults_to_none(self):
        plan = WorkoutPlan.objects.create(user=self.user, name='Scheda sciolta')
        self.assertIsNone(plan.folder)

    def test_deleting_folder_does_not_delete_plans(self):
        folder = PlanFolder.objects.create(user=self.user, name='Forza')
        plan = WorkoutPlan.objects.create(user=self.user, name='Scheda in cartella', folder=folder)
        folder.delete()
        plan.refresh_from_db()
        self.assertIsNone(plan.folder)
        self.assertTrue(WorkoutPlan.objects.filter(pk=plan.pk).exists())


class WorkoutSessionTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sessionuser', password='testpass')
        self.plan = WorkoutPlan.objects.create(user=self.user, name='Push Pull Legs')

    def test_session_creation(self):
        session = WorkoutSession.objects.create(
            user=self.user, date=date(2026, 1, 15), plan=self.plan, plan_name=self.plan.name
        )
        self.assertIn('Push Pull Legs', str(session))
        self.assertIn('2026-01-15', str(session))

    def test_plan_name_autofilled_from_plan(self):
        """plan_name viene derivato dalla scheda se non specificato."""
        session = WorkoutSession.objects.create(
            user=self.user, date=date.today(), plan=self.plan
        )
        self.assertEqual(session.plan_name, 'Push Pull Legs')

    def test_deleting_plan_keeps_session_history(self):
        """
        Lo storico deve sopravvivere alla cancellazione della scheda:
        il nome resta, il collegamento diventa nullo.
        """
        session = WorkoutSession.objects.create(
            user=self.user, date=date.today(), plan=self.plan
        )
        self.plan.delete()
        session.refresh_from_db()
        self.assertIsNone(session.plan)
        self.assertEqual(session.plan_name, 'Push Pull Legs')

    def test_session_without_plan_is_allowed(self):
        """Le sessioni importate da CSV possono non avere una scheda collegata."""
        session = WorkoutSession.objects.create(
            user=self.user, date=date.today(), plan_name='Vecchia scheda'
        )
        self.assertIsNone(session.plan)
        self.assertEqual(session.plan_name, 'Vecchia scheda')

    def test_same_plan_twice_same_day_rejected(self):
        WorkoutSession.objects.create(
            user=self.user, date=date(2026, 1, 15), plan_name='A'
        )
        with self.assertRaises(IntegrityError):
            WorkoutSession.objects.create(
                user=self.user, date=date(2026, 1, 15), plan_name='A'
            )

    def test_two_different_plans_same_day_allowed(self):
        WorkoutSession.objects.create(user=self.user, date=date(2026, 1, 15), plan_name='A')
        WorkoutSession.objects.create(user=self.user, date=date(2026, 1, 15), plan_name='B')
        self.assertEqual(WorkoutSession.objects.filter(date=date(2026, 1, 15)).count(), 2)

    def test_same_plan_same_day_different_users_allowed(self):
        other = User.objects.create_user('altrosession', password='testpass')
        WorkoutSession.objects.create(user=self.user, date=date(2026, 1, 15), plan_name='A')
        WorkoutSession.objects.create(user=other, date=date(2026, 1, 15), plan_name='A')
        self.assertEqual(WorkoutSession.objects.count(), 2)


class FreeWorkoutSessionTest(TestCase):
    """Allenamenti descritti a mano, non legati a nessuna scheda."""

    def setUp(self):
        self.user = User.objects.create_user('freeuser', password='testpass')

    def test_is_free_defaults_false(self):
        plan = WorkoutPlan.objects.create(user=self.user, name='Push Pull Legs')
        session = WorkoutSession.objects.create(
            user=self.user, date=date.today(), plan=plan
        )
        self.assertFalse(session.is_free)

    def test_free_session_has_no_plan(self):
        session = WorkoutSession.objects.create(
            user=self.user, date=date.today(), plan_name='Cardio', is_free=True
        )
        self.assertIsNone(session.plan)
        self.assertTrue(session.is_free)
        self.assertEqual(session.plan_name, 'Cardio')

    def test_imported_session_without_plan_is_not_free(self):
        """
        Distinzione che il solo `plan` nullo non potrebbe esprimere: una
        sessione importata da CSV con scheda sconosciuta non è un
        allenamento libero.
        """
        session = WorkoutSession.objects.create(
            user=self.user, date=date.today(), plan_name='Scheda Sparita'
        )
        self.assertIsNone(session.plan)
        self.assertFalse(session.is_free)

    def test_same_free_name_twice_same_day_rejected(self):
        WorkoutSession.objects.create(
            user=self.user, date=date(2026, 5, 4), plan_name='Cardio', is_free=True
        )
        with self.assertRaises(IntegrityError):
            WorkoutSession.objects.create(
                user=self.user, date=date(2026, 5, 4), plan_name='Cardio', is_free=True
            )

    def test_free_and_plan_session_coexist_same_day(self):
        plan = WorkoutPlan.objects.create(user=self.user, name='Push Pull Legs')
        WorkoutSession.objects.create(user=self.user, date=date(2026, 5, 4), plan=plan)
        WorkoutSession.objects.create(
            user=self.user, date=date(2026, 5, 4), plan_name='Cardio', is_free=True
        )
        self.assertEqual(WorkoutSession.objects.filter(date=date(2026, 5, 4)).count(), 2)
