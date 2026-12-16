"""Test di regressione per le correzioni di sicurezza su login e configurazione."""

import os
import subprocess
import sys

from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse


class LoginRedirectTest(TestCase):
    """Dopo il login `next` è seguito solo se resta su questo sito."""

    def setUp(self):
        User.objects.create_user(username='atleta', password='pass-di-prova-123')

    def login_with_next(self, next_url, **extra):
        return self.client.post(
            reverse('login', query={'next': next_url}),
            {'username': 'atleta', 'password': 'pass-di-prova-123'},
            **extra,
        )

    def test_internal_next_is_followed(self):
        response = self.login_with_next(reverse('workout_calendar'))
        self.assertRedirects(response, reverse('workout_calendar'), fetch_redirect_response=False)

    def test_missing_next_goes_to_dashboard(self):
        response = self.login_with_next('')
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

    def test_external_next_goes_to_dashboard(self):
        for next_url in (
            'https://evil.example/login',
            '//evil.example/login',
            '/\\evil.example/login',
            'javascript:alert(1)',
        ):
            with self.subTest(next_url=next_url):
                self.client.logout()
                response = self.login_with_next(next_url)
                self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

    def test_https_login_rejects_http_next(self):
        """Da una pagina HTTPS non si torna su HTTP, nemmeno sullo stesso host."""
        response = self.login_with_next('http://testserver/calendar/', secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('dashboard'))


class FailClosedSettingsTest(SimpleTestCase):
    """Se manca una variabile d'ambiente, la configurazione sceglie il lato sicuro."""

    # Le impostazioni si leggono una volta sola, all'import: serve un processo
    # nuovo. Il file .env locale è ignorato, altrimenti falserebbe l'esito.
    SCRIPT = (
        'import dotenv; dotenv.load_dotenv = lambda *args, **kwargs: False; '
        'from gymit import settings; print(settings.DEBUG)'
    )

    def load_settings(self, **variables):
        env = {k: v for k, v in os.environ.items() if k not in ('SECRET_KEY', 'DEBUG')}
        return subprocess.run(
            [sys.executable, '-c', self.SCRIPT],
            cwd=settings.BASE_DIR, env={**env, **variables},
            capture_output=True, text=True, timeout=60,
        )

    def test_missing_secret_key_stops_startup(self):
        result = self.load_settings()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ImproperlyConfigured', result.stderr)
        self.assertIn('SECRET_KEY', result.stderr)

    def test_debug_is_off_by_default(self):
        result = self.load_settings(SECRET_KEY='chiave-di-prova')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'False')

    def test_secret_key_is_optional_in_local_development(self):
        result = self.load_settings(DEBUG='True')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'True')
