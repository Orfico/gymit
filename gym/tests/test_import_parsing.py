"""Test della logica pura di parsing dell'import schede (nessun DB)."""

from django.test import SimpleTestCase

from gym.views.plans_io import PlanImportError, parse_plan_exercise_row


class ParsePlanExerciseRowTest(SimpleTestCase):
    def test_full_row(self):
        row = ['Panca Piana', 'Petto', '4', '8', '2', 'note qui', 'no']
        parsed = parse_plan_exercise_row(row, 1)
        self.assertEqual(parsed, {
            'name': 'Panca Piana',
            'muscle_group': 'Petto',
            'target_sets': 4,
            'target_reps': 8,
            'order': 2,
            'notes': 'note qui',
            'is_bodyweight': False,
        })

    def test_strips_whitespace(self):
        parsed = parse_plan_exercise_row(['  Squat  ', ' Gambe ', '3', '5'], 1)
        self.assertEqual(parsed['name'], 'Squat')
        self.assertEqual(parsed['muscle_group'], 'Gambe')

    def test_order_falls_back_to_line_number(self):
        # Colonna ordine assente -> usa line_no; non numerica -> idem.
        self.assertEqual(parse_plan_exercise_row(['Rematore', 'Schiena', '3', '10'], 7)['order'], 7)
        self.assertEqual(
            parse_plan_exercise_row(['Rematore', 'Schiena', '3', '10', 'x'], 7)['order'], 7
        )

    def test_bodyweight_variants_are_truthy(self):
        for token in ('si', 'sì', 'yes', 'true', '1'):
            row = ['Trazioni', 'Schiena', '3', '8', '1', '', token]
            self.assertTrue(parse_plan_exercise_row(row, 1)['is_bodyweight'], token)

    def test_bodyweight_absent_defaults_false(self):
        self.assertFalse(parse_plan_exercise_row(['Dip', 'Petto', '3', '8'], 1)['is_bodyweight'])

    def test_too_few_columns_raises_with_line_offset(self):
        with self.assertRaises(PlanImportError) as cm:
            parse_plan_exercise_row(['solo', 'due'], 1)
        # line_no 1 -> riga 3 nel messaggio (piano + intestazioni)
        self.assertEqual(str(cm.exception), 'Riga 3 non valida: dati insufficienti.')

    def test_non_integer_sets_reps_raises(self):
        with self.assertRaises(PlanImportError) as cm:
            parse_plan_exercise_row(['Panca', 'Petto', 'quattro', '8'], 2)
        self.assertEqual(
            str(cm.exception),
            'Riga 4: serie e ripetizioni devono essere numeri interi.',
        )
