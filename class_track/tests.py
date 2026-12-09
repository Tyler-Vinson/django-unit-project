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
        self.assertContains(response, 'School')


class AdminPortalTests(TestCase):
    def test_help_request_is_accepted_emailed_and_shown_to_admin(self):
        from django.contrib.auth import get_user_model
        from django.core import mail

        get_user_model().objects.create_user('boss', email='boss@example.com', password='x', is_staff=True)
        response = self.client.post(reverse('help'), {
            'name': 'Alex', 'email': 'alex@example.com', 'message': 'Need help',
        }, follow=True)
        self.assertContains(response, 'Your help request was submitted.')
        self.assertEqual(mail.outbox[0].to, ['boss@example.com'])
        self.assertContains(self.client.get(reverse('help_requests')), 'Need help')

    def setUp(self):
        from django.contrib.auth import get_user_model

        self.staff = get_user_model().objects.create_user(
            username='staff', password='test-password', is_staff=True
        )
        self.client.force_login(self.staff)
        self.url = reverse('admin_home')

    def test_create_and_link_student_login_without_admin_access(self):
        from django.contrib.auth import get_user_model
        from .models import Student

        student = Student.objects.create(name='Alex', grade=9)
        url = reverse('create_student_login', args=[student.pk])
        response = self.client.post(url, {
            'username': 'alex', 'password1': 'Safe-password-987!',
            'password2': 'Safe-password-987!', 'is_staff': 'on', 'is_superuser': 'on',
        })
        self.assertRedirects(response, self.url)
        student.refresh_from_db()
        user = student.user
        self.assertTrue(user.check_password('Safe-password-987!'))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(get_user_model().objects.filter(username='alex').count(), 1)

        self.client.logout()
        self.assertTrue(self.client.login(username='alex', password='Safe-password-987!'))
        self.assertEqual(self.client.get(reverse('student_home')).status_code, 200)
        for path in (reverse('admin_home'), reverse('create_student_login', args=[student.pk]), reverse('admin:index')):
            self.assertEqual(self.client.get(path).status_code, 302)
        self.assertEqual(self.client.post(url, {
            'username': 'other', 'password1': 'Safe-password-987!', 'password2': 'Safe-password-987!',
        }).status_code, 302)
        self.assertFalse(get_user_model().objects.filter(username='other').exists())

    def test_login_creation_rejects_invalid_password_and_existing_link(self):
        from django.contrib.auth import get_user_model
        from .models import Student

        student = Student.objects.create(name='Alex', grade=9)
        url = reverse('create_student_login', args=[student.pk])
        response = self.client.post(url, {
            'username': 'alex', 'password1': 'password1', 'password2': 'different',
        })
        self.assertContains(response, 'The two password fields didn')
        self.assertFalse(get_user_model().objects.filter(username='alex').exists())
        student.user = get_user_model().objects.create_user('existing', password='old')
        student.save()
        self.client.post(url, {
            'username': 'alex', 'password1': 'Safe-password-987!', 'password2': 'Safe-password-987!',
        })
        student.refresh_from_db()
        self.assertEqual(student.user.username, 'existing')
        self.assertFalse(get_user_model().objects.filter(username='alex').exists())

    def test_existing_student_login_can_be_linked_but_privileged_accounts_cannot(self):
        from django.contrib.auth import get_user_model
        from .models import Student

        users = get_user_model().objects
        student = Student.objects.create(name='Alex', grade=9)
        normal = users.create_user('student-login', password='test-password')
        unusual_superuser = users.create_user('superuser', is_superuser=True, is_staff=False)
        url = reverse('edit_student', args=[student.pk])
        response = self.client.post(url, {'name': 'Alex', 'grade': '9', 'user': unusual_superuser.pk})
        self.assertContains(response, 'Select a valid choice')
        student.refresh_from_db()
        self.assertIsNone(student.user)
        self.assertEqual(self.client.post(url, {'name': 'Alex', 'grade': '9', 'user': normal.pk}).status_code, 302)
        student.refresh_from_db()
        self.assertEqual(student.user, normal)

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


class StudentScheduleTests(TestCase):
    def setUp(self):
        from datetime import date
        from django.contrib.auth import get_user_model
        from .models import Course, SchoolYear, Student

        self.user = get_user_model().objects.create_user(username='alex', password='test-password')
        self.student = Student.objects.create(name='Alex', grade=9, user=self.user)
        self.year = SchoolYear.objects.create(
            label='2026-2027', start_date=date(2026, 8, 1),
            end_date=date(2027, 6, 1), period_count=2, is_current=True,
        )
        self.math = Course.objects.create(name='Math', teacher='Ms Smith', period=1)
        self.art = Course.objects.create(name='Art', teacher='Mr Jones', period=2)
        self.client.force_login(self.user)

    def test_schedule_saves_and_reloads_for_linked_student(self):
        from .models import Enrollment, ScheduleLock

        response = self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        self.assertRedirects(response, reverse('student_home'))
        self.assertEqual(Enrollment.objects.filter(student=self.student, school_year='2026-2027').count(), 2)
        self.assertTrue(ScheduleLock.objects.filter(student=self.student, school_year=self.year).exists())
        response = self.client.get(reverse('student_home'))
        self.assertContains(response, 'Your schedule is locked')
        self.assertContains(response, self.math.name)
        self.assertContains(response, self.art.name)
        self.assertContains(response, reverse('request_schedule_revision'))
        self.assertNotContains(response, 'name="period_1"')
        replacement = self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        self.assertContains(replacement, 'Your schedule is locked')
        self.assertEqual(Enrollment.objects.filter(student=self.student, is_current=True).count(), 2)

    def test_invalid_or_incomplete_schedule_is_rejected(self):
        from .models import Course, Enrollment, ScheduleLock

        archived = Course.objects.create(name='Old class', teacher='Teacher', period=1, archived=True)
        cases = (
            ({'period_1': str(self.art.pk)}, 1),
            ({'period_1': str(archived.pk)}, 1),
            ({'period_1': str(self.math.pk)}, 2),
        )
        for data, period in cases:
            with self.subTest(data=data):
                response = self.client.post(reverse('student_home'), data)
                self.assertContains(response, f'Select a valid class for period {period}.')
        self.assertFalse(Enrollment.objects.exists())
        self.assertFalse(ScheduleLock.objects.exists())

    def test_unassigned_legacy_enrollment_is_preserved(self):
        from .models import Course, Enrollment

        legacy = Course.objects.create(name='Legacy')
        enrollment = Enrollment.objects.create(student=self.student, course=legacy, school_year=self.year.label)
        self.client.post(reverse('student_home'), {'period_1': str(self.math.pk)})
        self.assertTrue(Enrollment.objects.filter(pk=enrollment.pk).exists())
        self.assertContains(self.client.get(reverse('student_home')), 'Legacy')

    def test_unlinked_user_cannot_choose_another_student(self):
        from django.contrib.auth import get_user_model
        from .models import Enrollment

        other = get_user_model().objects.create_user(username='other')
        self.client.force_login(other)
        response = self.client.post(reverse('student_home'), {'period_1': str(self.math.pk)})
        self.assertContains(response, 'Ask an admin to link your login')
        self.assertFalse(Enrollment.objects.exists())

    def test_evaluation_opens_at_three_quarters_and_is_private(self):
        from datetime import date
        from unittest.mock import patch
        from django.contrib.auth import get_user_model
        from .models import Enrollment, TeacherEvaluation

        enrollment = Enrollment.objects.create(
            student=self.student, course=self.math, school_year=self.year.label,
        )
        url = reverse('evaluate_teacher', args=[enrollment.pk])
        with patch('class_track.views.timezone.localdate', return_value=date(2027, 3, 16)):
            self.client.post(url, {'rating': 'green'})
            self.assertFalse(TeacherEvaluation.objects.exists())
        with patch('class_track.views.timezone.localdate', return_value=date(2027, 3, 17)):
            response = self.client.post(url, {'rating': 'green'})
            self.assertRedirects(response, reverse('teacher_evaluations'))
            self.assertEqual(TeacherEvaluation.objects.get().rating, 'green')
            self.assertContains(self.client.get(reverse('teacher_evaluations')), 'Positive')
            other = get_user_model().objects.create_user(username='other')
            self.client.force_login(other)
            self.assertEqual(self.client.post(url, {'rating': 'red'}).status_code, 404)
            self.assertEqual(TeacherEvaluation.objects.get().rating, 'green')

    def test_staff_can_manage_student_links_set_year_and_archive_class(self):
        from django.contrib.auth import get_user_model
        from .models import Enrollment, SchoolYear, Student

        staff = get_user_model().objects.create_user(username='teacher', is_staff=True)
        self.client.force_login(staff)
        unlinked = Student.objects.create(name='Sam', grade=10)
        response = self.client.post(reverse('edit_student', args=[unlinked.pk]), {
            'name': 'Sam', 'grade': '10', 'user': str(self.user.pk),
        })
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(Student.objects.get(pk=unlinked.pk).user_id)
        login = get_user_model().objects.create_user(username='sam')
        self.assertRedirects(self.client.post(reverse('edit_student', args=[unlinked.pk]), {
            'name': 'Sam', 'grade': '10', 'user': str(login.pk),
        }), reverse('admin_home'))
        unlinked.refresh_from_db()
        self.assertEqual(unlinked.user, login)
        enrollment = Enrollment.objects.create(
            student=self.student, course=self.math, school_year=self.year.label,
        )
        response = self.client.post(reverse('manage_classes'), {
            'action': 'archive', 'course_id': str(self.math.pk),
        })
        self.assertRedirects(response, reverse('manage_classes'))
        self.math.refresh_from_db()
        self.assertTrue(self.math.archived)
        self.assertTrue(Enrollment.objects.filter(pk=enrollment.pk).exists())
        response = self.client.post(reverse('manage_classes'), {
            'action': 'year', 'label': '2027-2028', 'start_date': '2027-08-01',
            'end_date': '2028-06-01', 'period_count': '2',
        })
        self.assertRedirects(response, reverse('manage_classes'))
        self.assertEqual(SchoolYear.objects.get(is_current=True).label, '2027-2028')

    def test_class_management_creates_and_protects_teacher_history(self):
        from django.contrib.auth import get_user_model
        from .models import Course, Enrollment

        staff = get_user_model().objects.create_user(username='teacher', is_staff=True)
        self.client.force_login(staff)
        response = self.client.post(reverse('manage_classes'), {
            'action': 'class', 'name': 'Science', 'teacher': 'Ms Green', 'period': '2',
        })
        self.assertRedirects(response, reverse('manage_classes'))
        course = Course.objects.get(name='Science')
        Enrollment.objects.create(student=self.student, course=course, school_year=self.year.label)
        response = self.client.post(reverse('manage_classes'), {
            'action': 'class', 'course_id': course.pk,
            'name': 'Science', 'teacher': 'Mr Blue', 'period': '2',
        })
        self.assertContains(response, 'Archive it and add a new class')
        course.refresh_from_db()
        self.assertEqual(course.teacher, 'Ms Green')

    def test_feature_pages_have_separate_navigation_and_permissions(self):
        response = self.client.get(reverse('student_home'))
        self.assertContains(response, reverse('teacher_evaluations'))
        self.assertContains(response, reverse('past_schedules'))
        self.assertNotContains(response, 'Your rating')
        self.assertContains(self.client.get(reverse('past_schedules')), 'No past schedules yet')
        for name in ('manage_classes', 'manage_enrollment', 'school_year_settings', 'end_school_year', 'meetings'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_ratings_show_anonymous_per_class_counts_beside_teacher(self):
        from .models import Course, Enrollment, Student, TeacherEvaluation

        other = Student.objects.create(name='Other student', grade=10)
        first = Enrollment.objects.create(student=self.student, course=self.math, school_year=self.year.label)
        second = Enrollment.objects.create(student=other, course=self.math, school_year=self.year.label)
        unrelated = Course.objects.create(name='Other', teacher='Other teacher', period=1)
        third = Enrollment.objects.create(student=other, course=unrelated, school_year=self.year.label)
        TeacherEvaluation.objects.create(enrollment=first, rating='green')
        TeacherEvaluation.objects.create(enrollment=second, rating='red')
        TeacherEvaluation.objects.create(enrollment=third, rating='green')

        response = self.client.get(reverse('student_home'))
        self.assertContains(response, 'Ms Smith')
        self.assertContains(response, '1 positive')
        self.assertContains(response, '0 neutral')
        self.assertContains(response, '1 negative')
        self.assertNotContains(response, 'Other student')
        courses = {
            course.name: course for slot in response.context['slots'] for course in slot['courses']
        }
        self.assertEqual(
            (courses['Math'].positive_count, courses['Math'].neutral_count, courses['Math'].negative_count),
            (1, 0, 1),
        )
        self.assertEqual(
            (courses['Other'].positive_count, courses['Other'].neutral_count, courses['Other'].negative_count),
            (1, 0, 0),
        )
        self.assertContains(self.client.get(reverse('teacher_evaluations')), '1 negative')

    def test_staff_pages_support_enrollment_and_school_year(self):
        from django.contrib.auth import get_user_model
        from .models import Enrollment, SchoolYear

        staff = get_user_model().objects.create_user(username='teacher', is_staff=True)
        self.client.force_login(staff)
        for name in ('manage_enrollment', 'school_year_settings', 'end_school_year', 'meetings'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertContains(self.client.post(reverse('manage_enrollment'), {}), 'This field is required.')
        self.assertContains(self.client.post(reverse('end_school_year'), {}), 'This field is required.')
        self.assertContains(self.client.get(reverse('meetings')), 'not available yet')
        response = self.client.post(reverse('manage_enrollment'), {
            'enrollment-student': self.student.pk, 'enrollment-course': self.math.pk,
            'enrollment-school_year': '2026-2027', 'enrollment-is_current': 'on',
        })
        self.assertRedirects(response, reverse('manage_enrollment'))
        self.assertTrue(Enrollment.objects.filter(student=self.student, course=self.math).exists())
        response = self.client.post(reverse('school_year_settings'), {
            'label': '2027-2028', 'start_date': '2027-08-01',
            'end_date': '2028-06-01', 'period_count': '2',
        })
        self.assertRedirects(response, reverse('school_year_settings'))
        self.assertEqual(SchoolYear.objects.get(is_current=True).label, '2027-2028')

    def test_revision_requires_a_complete_schedule_and_only_one_pending_request(self):
        from .models import Course, Enrollment, ScheduleRevision

        self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        replacement = Course.objects.create(name='Science', teacher='Ms Green', period=1)
        url = reverse('request_schedule_revision')
        response = self.client.post(url, {'period_1': str(replacement.pk)})
        self.assertContains(response, 'Select a valid class for period 2.')
        self.assertFalse(ScheduleRevision.objects.exists())
        response = self.client.post(url, {
            'period_1': str(replacement.pk), 'period_2': str(self.art.pk),
        })
        self.assertRedirects(response, reverse('student_home'))
        self.assertEqual(ScheduleRevision.objects.count(), 1)
        self.assertTrue(Enrollment.objects.filter(student=self.student, course=self.math, is_current=True).exists())
        self.assertFalse(Enrollment.objects.filter(student=self.student, course=replacement).exists())
        response = self.client.post(url, {
            'period_1': str(replacement.pk), 'period_2': str(self.art.pk),
        }, follow=True)
        self.assertContains(response, 'awaiting review')
        self.assertEqual(ScheduleRevision.objects.count(), 1)

    def test_admin_approval_preserves_removed_enrollment_and_rating(self):
        from django.contrib.auth import get_user_model
        from .models import Course, Enrollment, ScheduleRevision, TeacherEvaluation

        self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        old = Enrollment.objects.get(student=self.student, course=self.math, is_current=True)
        evaluation = TeacherEvaluation.objects.create(enrollment=old, rating='green')
        replacement = Course.objects.create(name='Science', teacher='Ms Green', period=1)
        self.client.post(reverse('request_schedule_revision'), {
            'period_1': str(replacement.pk), 'period_2': str(self.art.pk),
        })
        revision = ScheduleRevision.objects.get()
        url = reverse('review_schedule_revisions')
        self.assertEqual(self.client.post(url, {
            'revision_id': revision.pk, 'action': 'approve',
        }).status_code, 302)
        revision.refresh_from_db()
        self.assertEqual(revision.status, ScheduleRevision.Status.PENDING)
        staff = get_user_model().objects.create_user(username='staff', is_staff=True)
        self.client.force_login(staff)
        page = self.client.get(url)
        self.assertContains(page, 'Current schedule')
        self.assertContains(page, 'Science')
        self.assertRedirects(self.client.post(url, {
            'revision_id': revision.pk, 'action': 'approve',
        }), url)
        revision.refresh_from_db()
        old.refresh_from_db()
        self.assertEqual(revision.status, ScheduleRevision.Status.APPROVED)
        self.assertEqual(revision.reviewed_by, staff)
        self.assertIsNotNone(revision.reviewed_at)
        self.assertFalse(old.is_current)
        self.assertTrue(TeacherEvaluation.objects.filter(pk=evaluation.pk).exists())
        self.assertTrue(Enrollment.objects.filter(student=self.student, course=replacement, is_current=True).exists())
        self.assertTrue(Enrollment.objects.filter(student=self.student, course=self.art, is_current=True).exists())
        self.client.force_login(self.user)
        self.client.post(reverse('request_schedule_revision'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        second_revision = ScheduleRevision.objects.get(status=ScheduleRevision.Status.PENDING)
        self.client.force_login(staff)
        self.client.post(url, {'revision_id': second_revision.pk, 'action': 'approve'})
        old.refresh_from_db()
        self.assertTrue(old.is_current)
        self.assertTrue(TeacherEvaluation.objects.filter(pk=evaluation.pk, enrollment=old).exists())
        self.assertFalse(Enrollment.objects.get(student=self.student, course=replacement).is_current)

    def test_rejection_keeps_schedule_and_allows_a_new_request(self):
        from django.contrib.auth import get_user_model
        from .models import Course, Enrollment, ScheduleRevision

        self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        replacement = Course.objects.create(name='Science', teacher='Ms Green', period=1)
        data = {'period_1': str(replacement.pk), 'period_2': str(self.art.pk)}
        self.client.post(reverse('request_schedule_revision'), data)
        revision = ScheduleRevision.objects.get()
        staff = get_user_model().objects.create_user(username='staff', is_staff=True)
        self.client.force_login(staff)
        self.client.post(reverse('review_schedule_revisions'), {
            'revision_id': revision.pk, 'action': 'reject',
        })
        revision.refresh_from_db()
        self.assertEqual(revision.status, ScheduleRevision.Status.REJECTED)
        self.assertTrue(Enrollment.objects.filter(student=self.student, course=self.math, is_current=True).exists())
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('student_home')), 'Rejected')
        self.assertRedirects(self.client.post(reverse('request_schedule_revision'), data), reverse('student_home'))
        self.assertEqual(ScheduleRevision.objects.count(), 2)

    def test_admin_cannot_approve_changed_class_or_stale_schedule(self):
        from django.contrib.auth import get_user_model
        from .models import Course, Enrollment, ScheduleRevision

        self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        replacement = Course.objects.create(name='Science', teacher='Ms Green', period=1)
        self.client.post(reverse('request_schedule_revision'), {
            'period_1': str(replacement.pk), 'period_2': str(self.art.pk),
        })
        revision = ScheduleRevision.objects.get()
        staff = get_user_model().objects.create_user(username='staff', is_staff=True)
        self.client.force_login(staff)
        replacement.name = 'Changed science'
        replacement.save(update_fields=['name'])
        url = reverse('review_schedule_revisions')
        response = self.client.post(url, {
            'revision_id': revision.pk, 'action': 'approve',
        }, follow=True)
        self.assertContains(response, 'changed since submission')
        revision.refresh_from_db()
        self.assertEqual(revision.status, ScheduleRevision.Status.PENDING)
        self.assertTrue(Enrollment.objects.filter(student=self.student, course=self.math, is_current=True).exists())
        replacement.name = 'Science'
        replacement.save(update_fields=['name'])
        Enrollment.objects.create(student=self.student, course=replacement, school_year=self.year.label)
        response = self.client.post(url, {
            'revision_id': revision.pk, 'action': 'approve',
        }, follow=True)
        self.assertContains(response, 'changed since submission')
        revision.refresh_from_db()
        self.assertEqual(revision.status, ScheduleRevision.Status.PENDING)

    def test_existing_enrollments_are_locked_by_migration(self):
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps
        from .models import Enrollment, ScheduleLock, Student

        Enrollment.objects.create(student=self.student, course=self.math, school_year=self.year.label)
        other = Student.objects.create(name='Other', grade=10)
        Enrollment.objects.create(student=other, course=self.art, school_year=self.year.label, is_current=False)
        migration = import_module('class_track.migrations.0003_schedulelock_schedulerevision_schedulerevisionitem_and_more')
        migration.lock_existing_schedules(apps, SimpleNamespace(connection=SimpleNamespace(alias='default')))
        self.assertTrue(ScheduleLock.objects.filter(student=self.student, school_year=self.year).exists())
        self.assertFalse(ScheduleLock.objects.filter(student=other, school_year=self.year).exists())
        self.assertContains(self.client.get(reverse('student_home')), 'Your schedule is locked')

    def test_class_info_button_shows_description(self):
        self.math.description = 'Learn about numbers.'
        self.math.save()
        self.client.post(reverse('student_home'), {f'period_{n}': '' for n in range(1, 3)})
        response = self.client.get(reverse('student_home'))
        self.assertContains(response, 'Learn about numbers.')
        self.assertContains(response, 'class-info')

    def test_ai_recommendation_validates_picks(self):
        from unittest.mock import patch
        from .ai import validate_picks

        options = [{'period': 1, 'classes': [{'id': 5}]}, {'period': 2, 'classes': [{'id': 6}]}]
        picks = {'1': {'id': 5, 'reason': 'ok'}, '2': {'id': 99}}
        self.assertEqual(validate_picks(picks, options), {1: {'id': 5, 'reason': 'ok'}})
        self.assertEqual(validate_picks('junk', options), {})
        response = self.client.post(reverse('recommend_schedule'), {'interests': 'art'})
        self.assertEqual(response.status_code, 503)
        with patch('class_track.views.recommend_courses', return_value={1: {'id': self.math.pk, 'reason': 'x'}}):
            response = self.client.post(reverse('recommend_schedule'), {'interests': 'math'})
        self.assertEqual(response.json()['picks']['1']['id'], self.math.pk)
        self.assertEqual(self.client.post(reverse('recommend_schedule'), {}).status_code, 400)

    def test_past_schedules_show_ended_years_only(self):
        from .models import Enrollment

        Enrollment.objects.create(student=self.student, course=self.math, school_year='2024-2025', is_current=False)
        Enrollment.objects.create(student=self.student, course=self.art, school_year='2024-2025', is_current=False, dropped=True)
        Enrollment.objects.create(student=self.student, course=self.art, school_year=self.year.label, is_current=False)
        response = self.client.get(reverse('past_schedules'))
        self.assertContains(response, '2024-2025')
        self.assertContains(response, self.math.name)
        self.assertNotContains(response, self.art.name)
        self.assertNotContains(response, self.year.label)

    def test_schedule_lock_is_per_student_and_school_year(self):
        from datetime import date
        from .models import ScheduleLock, SchoolYear

        self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        self.year.is_current = False
        self.year.save(update_fields=['is_current'])
        next_year = SchoolYear.objects.create(
            label='2027-2028', start_date=date(2027, 8, 1),
            end_date=date(2028, 6, 1), period_count=2, is_current=True,
        )
        self.assertNotContains(self.client.get(reverse('student_home')), 'Your schedule is locked')
        self.assertRedirects(self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        }), reverse('student_home'))
        self.assertTrue(ScheduleLock.objects.filter(student=self.student, school_year=next_year).exists())
        self.assertEqual(ScheduleLock.objects.filter(student=self.student).count(), 2)

    def test_approval_is_rejected_after_school_year_rollover(self):
        from django.contrib.auth import get_user_model
        from .models import Course, Enrollment, ScheduleRevision, YearRollover

        self.client.post(reverse('student_home'), {
            'period_1': str(self.math.pk), 'period_2': str(self.art.pk),
        })
        replacement = Course.objects.create(name='Science', teacher='Ms Green', period=1)
        self.client.post(reverse('request_schedule_revision'), {
            'period_1': str(replacement.pk), 'period_2': str(self.art.pk),
        })
        revision = ScheduleRevision.objects.get()
        YearRollover.objects.create(start_year=2026)
        self.assertContains(self.client.get(reverse('student_home')), 'This school year has ended')
        self.assertRedirects(self.client.get(reverse('request_schedule_revision')), reverse('student_home'))
        staff = get_user_model().objects.create_user(username='staff', is_staff=True)
        self.client.force_login(staff)
        response = self.client.post(reverse('review_schedule_revisions'), {
            'revision_id': revision.pk, 'action': 'approve',
        }, follow=True)
        self.assertContains(response, 'changed since submission')
        revision.refresh_from_db()
        self.assertEqual(revision.status, ScheduleRevision.Status.PENDING)
        self.assertTrue(Enrollment.objects.filter(student=self.student, course=self.math, is_current=True).exists())

    def test_existing_enrollment_is_locked_when_its_year_is_configured(self):
        from django.contrib.auth import get_user_model
        from .models import Enrollment, ScheduleLock, SchoolYear

        Enrollment.objects.create(student=self.student, course=self.math, school_year='2027-2028')
        staff = get_user_model().objects.create_user(username='staff', is_staff=True)
        self.client.force_login(staff)
        self.assertRedirects(self.client.post(reverse('school_year_settings'), {
            'label': '2027-2028', 'start_date': '2027-08-01',
            'end_date': '2028-06-01', 'period_count': '2',
        }), reverse('school_year_settings'))
        new_year = SchoolYear.objects.get(label='2027-2028')
        self.assertTrue(ScheduleLock.objects.filter(student=self.student, school_year=new_year).exists())
