from django.test import TestCase
from django.urls import reverse


class LoginPageTests(TestCase):
    def test_login_choice_page_links_to_student_and_admin_logins(self):
        response = self.client.get(reverse('login_choice'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('login'))
        self.assertContains(response, reverse('admin_login'))

    def test_student_login_redirects_to_student_page(self):
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user(username='kid', password='test-password')

        response = self.client.post(
            reverse('login'),
            {'username': 'kid', 'password': 'test-password'},
        )

        self.assertRedirects(response, reverse('student_home'))

    def test_blank_destination_pages_load(self):
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user(
            username='boss2', password='test-password', is_staff=True
        )
        self.client.login(username='boss2', password='test-password')

        for name in ('student_home', 'admin_home'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_student_credentials_are_rejected_by_admin_login(self):
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user(username='kid2', password='test-password')

        response = self.client.post(
            reverse('admin_login'),
            {'username': 'kid2', 'password': 'test-password'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_student_cannot_open_admin_portal(self):
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user(username='kid3', password='test-password')
        self.client.login(username='kid3', password='test-password')

        response = self.client.get(reverse('admin_home'))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('admin_login')))

    def test_admin_login_redirects_to_admin_portal(self):
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user(
            username='boss', password='test-password', is_staff=True
        )

        response = self.client.post(
            reverse('admin_login'),
            {'username': 'boss', 'password': 'test-password'},
        )

        self.assertRedirects(response, '/admin-portal/', fetch_redirect_response=False)

    def test_login_page_renders_authentication_form(self):
        response = self.client.get(reverse('login'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'Welcome back')
