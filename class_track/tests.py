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


class AdminPortalTests(TestCase):
    def test_help_page_accepts_a_request(self):
        response = self.client.post(reverse('help'), {
            'name': 'Alex', 'email': 'alex@example.com', 'message': 'Need help',
        }, follow=True)

        self.assertContains(response, 'Your help request was submitted.')

    def test_login_page_has_photo_placeholder(self):
        self.assertContains(self.client.get(reverse('login')), 'School')

    def setUp(self):
        from django.contrib.auth import get_user_model

        self.staff = get_user_model().objects.create_user(
            username='staff', password='test-password', is_staff=True
        )
        self.client.force_login(self.staff)
        self.url = reverse('admin_home')

    def test_add_student_and_show_empty_class_lists(self):
        from .models import Student

        response = self.client.post(self.url, {
            'action': 'student', 'student-name': 'Alex', 'student-grade': '9',
        }, follow=True)

        self.assertEqual(Student.objects.get(name='Alex').grade, 9)
        self.assertContains(response, 'Alex')
        self.assertContains(response, 'No current classes.')
        self.assertContains(response, 'No previous classes.')

    def test_invalid_grade_is_not_saved(self):
        from .models import Student

        response = self.client.post(self.url, {
            'action': 'student', 'student-name': 'Alex', 'student-grade': '13',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Select a valid choice')
        self.assertFalse(Student.objects.exists())

    def test_course_enrollment_and_history_are_shown(self):
        from .models import Course, Enrollment, Student

        student = Student.objects.create(name='Alex', grade=9)
        response = self.client.post(self.url, {
            'action': 'course', 'course-name': 'Math',
        })
        self.assertEqual(response.status_code, 302)
        course = Course.objects.get(name='Math')
        response = self.client.post(self.url, {
            'action': 'enrollment', 'enrollment-student': student.pk,
            'enrollment-course': course.pk, 'enrollment-school_year': '2026-2027',
            'enrollment-is_current': 'on',
        }, follow=True)
        self.assertContains(response, 'Math (2026-2027)')
        self.assertTrue(Enrollment.objects.get().is_current)

    def test_rollover_promotes_once_and_preserves_history(self):
        from .models import Course, Enrollment, Student, YearRollover

        freshman = Student.objects.create(name='Alex', grade=9)
        senior = Student.objects.create(name='Sam', grade=12)
        alumnus = Student.objects.create(name='Pat', grade=12, graduated=True)
        course = Course.objects.create(name='Math')
        enrollment = Enrollment.objects.create(
            student=freshman, course=course, school_year='2026-2027',
        )
        future = Enrollment.objects.create(
            student=freshman, course=course, school_year='2027-2028',
        )
        data = {'action': 'rollover', 'rollover-start_year': '2026', 'rollover-confirm': 'on'}
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(self.client.post(self.url, data).status_code, 200)
        freshman.refresh_from_db()
        senior.refresh_from_db()
        alumnus.refresh_from_db()
        enrollment.refresh_from_db()
        future.refresh_from_db()
        self.assertEqual(freshman.grade, 10)
        self.assertTrue(senior.graduated)
        self.assertTrue(alumnus.graduated)
        self.assertFalse(enrollment.is_current)
        self.assertTrue(future.is_current)
        self.assertEqual(YearRollover.objects.count(), 1)
        response = self.client.get(self.url)
        self.assertContains(response, 'Math (2026-2027)')
        self.assertContains(response, 'Math (2027-2028)')

    def test_rollover_requires_confirmation_and_rejects_skipped_year(self):
        from .models import Student, YearRollover

        student = Student.objects.create(name='Alex', grade=9)
        self.client.post(self.url, {'action': 'rollover', 'rollover-start_year': '2026'})
        student.refresh_from_db()
        self.assertEqual(student.grade, 9)
        self.assertFalse(YearRollover.objects.exists())
        YearRollover.objects.create(start_year=2026)
        response = self.client.post(self.url, {
            'action': 'rollover', 'rollover-start_year': '2028', 'rollover-confirm': 'on',
        })
        self.assertContains(response, 'The next rollover must be for 2027.')
        student.refresh_from_db()
        self.assertEqual(student.grade, 9)

    def test_non_staff_cannot_submit_forms(self):
        from django.contrib.auth import get_user_model
        from .models import Student

        user = get_user_model().objects.create_user(username='student', password='test-password')
        self.client.force_login(user)
        response = self.client.post(self.url, {
            'action': 'student', 'student-name': 'Alex', 'student-grade': '9',
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Student.objects.exists())

    def test_invalid_or_finished_school_year_is_rejected(self):
        from .models import Course, Enrollment, Student, YearRollover

        student = Student.objects.create(name='Alex', grade=9)
        course = Course.objects.create(name='Math')
        data = {
            'action': 'enrollment', 'enrollment-student': student.pk,
            'enrollment-course': course.pk, 'enrollment-school_year': '2026-2028',
            'enrollment-is_current': 'on',
        }
        response = self.client.post(self.url, data)
        self.assertContains(response, 'The end year must follow the start year.')
        YearRollover.objects.create(start_year=2026)
        data['enrollment-school_year'] = '2026-2027'
        response = self.client.post(self.url, data)
        self.assertContains(response, 'This school year has already ended.')
        self.assertFalse(Enrollment.objects.exists())
