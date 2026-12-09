from datetime import timedelta
from math import ceil

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    ClassManagementForm, CourseForm, EnrollmentForm, HelpForm, RolloverForm,
    SchoolYearForm, StudentForm, StudentLoginForm, TeacherEvaluationForm,
)
from .models import (
    Course, Enrollment, ScheduleLock, ScheduleRevision, ScheduleRevisionItem,
    HelpRequest, SchoolYear, Student, YearRollover,
)
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.http import JsonResponse

from .ai import RecommendationError, recommend_courses


def classes_with_ratings():
    return Course.objects.annotate(
        positive_count=Count('enrollment__evaluation', filter=Q(enrollment__evaluation__rating='green')),
        neutral_count=Count('enrollment__evaluation', filter=Q(enrollment__evaluation__rating='yellow')),
        negative_count=Count('enrollment__evaluation', filter=Q(enrollment__evaluation__rating='red')),
    )


def schedule_context(student, year):
    enrollments = list(Enrollment.objects.filter(
        student=student, school_year=year.label, is_current=True,
    ).select_related('course', 'evaluation'))
    by_period = {}
    unassigned = []
    for enrollment in enrollments:
        period = enrollment.course.period
        if period is None or period > year.period_count:
            unassigned.append(enrollment)
        else:
            by_period.setdefault(period, []).append(enrollment)
    conflicts = any(len(items) > 1 for items in by_period.values())
    courses = list(classes_with_ratings().filter(archived=False, period__lte=year.period_count)
                   .order_by('name', 'pk'))
    archived_ids = [
        enrollment.course_id for enrollment in enrollments
        if enrollment.course.archived and enrollment.course.period
    ]
    courses.extend(classes_with_ratings().filter(pk__in=archived_ids))
    course_map = {course.pk: course for course in courses}
    slots = []
    for period in range(1, year.period_count + 1):
        chosen = by_period.get(period, [])
        slots.append({
            'number': period,
            'selected': chosen[0].course_id if len(chosen) == 1 else None,
            'entries': [
                {'enrollment': item, 'course': course_map.get(item.course_id, item.course)}
                for item in chosen
            ],
            'courses': [course for course in courses if course.period == period],
        })
    return {
        'slots': slots, 'unassigned': unassigned, 'conflicts': conflicts,
        'enrollments': enrollments, 'courses': courses,
    }


def validate_schedule_selection(request, year, courses):
    selected, errors = {}, []
    course_map = {str(course.pk): course for course in courses}
    for period in range(1, year.period_count + 1):
        course = course_map.get(request.POST.get(f'period_{period}', ''))
        if not course or course.period != period:
            errors.append(f'Select a valid class for period {period}.')
        else:
            selected[period] = course
    return selected, errors


def preserve_schedule_choices(request, slots):
    for slot in slots:
        value = request.POST.get(f"period_{slot['number']}", '')
        slot['selected'] = next(
            (course.pk for course in slot['courses'] if str(course.pk) == value), None,
        )


def apply_schedule(student, year, selected, enrollments):
    selected_ids = {course.pk for course in selected.values()}
    existing_ids, removed_ids = set(), []
    for enrollment in enrollments:
        if enrollment.course_id not in selected_ids or enrollment.course_id in existing_ids:
            removed_ids.append(enrollment.pk)
        else:
            existing_ids.add(enrollment.course_id)
    Enrollment.objects.filter(pk__in=removed_ids).update(is_current=False, dropped=True)
    for course in selected.values():
        if course.pk not in existing_ids:
            previous = Enrollment.objects.filter(
                student=student, course=course, school_year=year.label, is_current=False,
            ).order_by('-pk').first()
            if previous:
                previous.is_current = True
                previous.dropped = False
                previous.save(update_fields=['is_current', 'dropped'])
            else:
                Enrollment.objects.create(student=student, course=course, school_year=year.label)


@login_required(login_url='login')
@transaction.atomic
def student_home(request):
    students = Student.objects.filter(user=request.user)
    if request.method == 'POST':
        students = students.select_for_update()
    student = students.first()
    years = SchoolYear.objects.filter(is_current=True)
    if request.method == 'POST':
        years = years.select_for_update()
    year = years.first()
    context = {'student': student, 'year': year}
    if not student or not year:
        return render(request, 'main/student_home.html', context)

    data = schedule_context(student, year)
    lock = ScheduleLock.objects.filter(student=student, school_year=year).first()
    latest = ScheduleRevision.objects.filter(schedule=lock).order_by('-submitted_at', '-pk').first() if lock else None
    year_ended = YearRollover.objects.filter(start_year=int(year.label[:4])).exists()
    context.update(data, schedule_lock=lock, latest_revision=latest, year_ended=year_ended)
    if request.method == 'POST':
        errors = []
        if lock:
            errors.append('Your schedule is locked. Submit a revision request instead.')
        if student.graduated:
            errors.append('Graduated students cannot change their current schedule.')
        if year_ended:
            errors.append('This school year has ended; schedules cannot be changed.')
        if data['conflicts']:
            errors.append('Your schedule has conflicting classes. Ask an admin to resolve them.')
        selected, selection_errors = validate_schedule_selection(request, year, data['courses'])
        errors.extend(selection_errors)
        if not errors:
            apply_schedule(student, year, selected, data['enrollments'])
            ScheduleLock.objects.create(student=student, school_year=year)
            messages.success(request, 'Your schedule was saved and locked.')
            return redirect('student_home')
        preserve_schedule_choices(request, data['slots'])
        context['errors'] = errors
    return render(request, 'main/student_home.html', context)


@login_required(login_url='login')
@transaction.atomic
def request_schedule_revision(request):
    students = Student.objects.filter(user=request.user)
    if request.method == 'POST':
        students = students.select_for_update()
    student = students.first()
    years = SchoolYear.objects.filter(is_current=True)
    if request.method == 'POST':
        years = years.select_for_update()
    year = years.first()
    if not student or not year:
        messages.error(request, 'A linked student and current school year are required.')
        return redirect('student_home')
    lock = ScheduleLock.objects.filter(student=student, school_year=year).first()
    if not lock:
        messages.error(request, 'Save your schedule before requesting a revision.')
        return redirect('student_home')
    if student.graduated or YearRollover.objects.filter(start_year=int(year.label[:4])).exists():
        messages.error(request, 'This schedule can no longer be changed.')
        return redirect('student_home')
    if ScheduleRevision.objects.filter(schedule=lock, status=ScheduleRevision.Status.PENDING).exists():
        messages.error(request, 'Your existing revision request is awaiting review.')
        return redirect('student_home')
    data = schedule_context(student, year)
    context = {'student': student, 'year': year, **data}
    if request.method == 'POST':
        selected, errors = validate_schedule_selection(request, year, data['courses'])
        if not errors and {course.pk for course in selected.values()} == {
            enrollment.course_id for enrollment in data['enrollments']
        } and len(data['enrollments']) == len(selected):
            errors.append('Choose at least one change before submitting a revision.')
        if not errors:
            try:
                with transaction.atomic():
                    revision = ScheduleRevision.objects.create(
                        schedule=lock,
                        base_enrollment_ids=sorted(item.pk for item in data['enrollments']),
                    )
                    ScheduleRevisionItem.objects.bulk_create([
                        ScheduleRevisionItem(
                            revision=revision, period=period, course=course,
                            course_name=course.name, teacher_name=course.teacher,
                        )
                        for period, course in selected.items()
                    ])
            except IntegrityError:
                if not ScheduleRevision.objects.filter(schedule=lock, status=ScheduleRevision.Status.PENDING).exists():
                    raise
                errors.append('Your existing revision request is awaiting review.')
            else:
                messages.success(request, 'Your revision was submitted for admin review.')
                return redirect('student_home')
        preserve_schedule_choices(request, data['slots'])
        context['errors'] = errors
    return render(request, 'main/request_schedule_revision.html', context)


@login_required(login_url='login')
def teacher_evaluations(request):
    student = Student.objects.filter(user=request.user).first()
    evaluations = []
    if student:
        years = {year.label: year for year in SchoolYear.objects.all()}
        enrollments = list(Enrollment.objects.filter(student=student).select_related('course', 'evaluation'))
        courses = {
            course.pk: course for course in classes_with_ratings().filter(
                pk__in=[enrollment.course_id for enrollment in enrollments]
            )
        }
        for enrollment in enrollments:
            year = years.get(enrollment.school_year)
            if year:
                opens = year.start_date + timedelta(
                    days=ceil((year.end_date - year.start_date).days * 0.75)
                )
                evaluations.append({
                    'enrollment': enrollment, 'course': courses[enrollment.course_id],
                    'opens': opens, 'available': timezone.localdate() >= opens,
                })
    return render(request, 'main/teacher_evaluations.html', {
        'student': student, 'evaluations': evaluations,
    })


@login_required(login_url='login')
@require_POST
def recommend_schedule(request):
    student = Student.objects.filter(user=request.user).first()
    year = SchoolYear.objects.filter(is_current=True).first()
    interests = request.POST.get('interests', '').strip()[:500]
    if not student or not year:
        return JsonResponse({'error': 'No schedule is available for you yet.'}, status=400)
    if not interests:
        return JsonResponse({'error': 'Tell the helper what you are interested in.'}, status=400)
    try:
        picks = recommend_courses(interests, schedule_context(student, year)['slots'])
    except RecommendationError as error:
        return JsonResponse({'error': str(error)}, status=503)
    return JsonResponse({'picks': picks})


@login_required(login_url='login')
def past_schedules(request):
    student = Student.objects.filter(user=request.user).first()
    schedules = []
    if student:
        years = {year.label: year for year in SchoolYear.objects.all()}
        enrollments = Enrollment.objects.filter(
            student=student, dropped=False, is_current=False,
        ).select_related('course').order_by('school_year', 'course__period', 'course__name')
        grouped = {}
        for enrollment in enrollments:
            year = years.get(enrollment.school_year)
            if year and year.is_current:
                continue
            grouped.setdefault(enrollment.school_year, []).append(enrollment)
        schedules = [
            {'label': label, 'enrollments': items}
            for label, items in sorted(grouped.items(), reverse=True)
        ]
    return render(request, 'main/past_schedules.html', {
        'student': student, 'schedules': schedules,
    })


staff_required = user_passes_test(
    lambda user: user.is_active and user.is_staff, login_url='/login/admin/'
)


@staff_required
def manage_classes(request):
    class_form = ClassManagementForm()
    edit_course = None
    edit_id = request.GET.get('edit')
    if edit_id:
        if not edit_id.isdecimal():
            raise Http404('Class not found.')
        edit_course = get_object_or_404(Course, pk=edit_id, archived=False)
        class_form = ClassManagementForm(instance=edit_course)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'year':
            return school_year_settings(request, success_url='manage_classes')
        elif action == 'class':
            course_id = request.POST.get('course_id')
            if course_id:
                if not course_id.isdecimal():
                    raise Http404('Class not found.')
                edit_course = get_object_or_404(Course, pk=course_id, archived=False)
            class_form = ClassManagementForm(request.POST, instance=edit_course)
            if class_form.is_valid():
                class_form.save()
                messages.success(request, 'Class saved.')
                return redirect('manage_classes')
        elif action == 'archive':
            course_id = request.POST.get('course_id', '')
            if not course_id.isdecimal():
                raise Http404('Class not found.')
            course = get_object_or_404(Course, pk=course_id, archived=False)
            course.archived = True
            course.save(update_fields=['archived'])
            messages.success(request, 'Class archived; existing enrollments were kept.')
            return redirect('manage_classes')
        else:
            return render(request, 'main/manage_classes.html', {
                'class_form': class_form,
                'courses': classes_with_ratings().filter(archived=False),
                'action_error': 'Unknown action.',
            }, status=400)
    return render(request, 'main/manage_classes.html', {
        'class_form': class_form, 'edit_course': edit_course,
        'courses': classes_with_ratings().filter(archived=False).order_by('period', 'name'),
    })


@staff_required
def school_year_settings(request, success_url='school_year_settings'):
    current = SchoolYear.objects.filter(is_current=True).first()
    form = SchoolYearForm(instance=current)
    if request.method == 'POST':
        existing = SchoolYear.objects.filter(label=request.POST.get('label', '')).first()
        form = SchoolYearForm(request.POST, instance=existing)
        if form.is_valid():
            with transaction.atomic():
                SchoolYear.objects.filter(is_current=True).update(is_current=False)
                year = form.save(commit=False)
                year.is_current = True
                year.save()
                if not existing:
                    student_ids = Enrollment.objects.filter(
                        school_year=year.label, is_current=True,
                    ).values_list('student_id', flat=True).distinct()
                    for student_id in student_ids:
                        ScheduleLock.objects.get_or_create(student_id=student_id, school_year=year)
            messages.success(request, 'Current school year saved.')
            return redirect(success_url)
    return render(request, 'main/school_year_settings.html', {'form': form})


@staff_required
def meetings(request):
    return render(request, 'main/meetings.html')


@staff_required
@transaction.atomic
def review_schedule_revisions(request):
    if request.method == 'POST':
        revision_id = request.POST.get('revision_id', '')
        action = request.POST.get('action')
        if not revision_id.isdecimal() or action not in ('approve', 'reject'):
            return render(request, 'main/review_schedule_revisions.html', {
                'error': 'Select a valid revision and action.',
                'revisions': pending_schedule_revisions(),
            }, status=400)
        initial = get_object_or_404(ScheduleRevision.objects.select_related('schedule'), pk=revision_id)
        student = Student.objects.select_for_update().get(pk=initial.schedule.student_id)
        revision = get_object_or_404(
            ScheduleRevision.objects.select_for_update().select_related('schedule__school_year'),
            pk=revision_id,
        )
        if revision.status != ScheduleRevision.Status.PENDING:
            messages.error(request, 'This revision has already been reviewed.')
            return redirect('review_schedule_revisions')
        year = SchoolYear.objects.select_for_update().get(pk=revision.schedule.school_year_id)
        if action == 'approve':
            enrollments = list(Enrollment.objects.filter(
                student=student, school_year=year.label, is_current=True,
            ).select_related('course'))
            items = list(ScheduleRevisionItem.objects.filter(revision=revision).select_related('course').order_by('period'))
            current_ids = sorted(item.pk for item in enrollments)
            current_courses = {item.course_id for item in enrollments}
            valid_periods = [item.period for item in items] == list(range(1, year.period_count + 1))
            valid_courses = all(
                item.course.period == item.period
                and item.course.name == item.course_name
                and item.course.teacher == item.teacher_name
                and (not item.course.archived or item.course_id in current_courses)
                for item in items
            )
            if (
                not year.is_current or student.graduated
                or YearRollover.objects.filter(start_year=int(year.label[:4])).exists()
                or current_ids != revision.base_enrollment_ids
                or not valid_periods or not valid_courses
            ):
                messages.error(request, 'The schedule or classes changed since submission. Reject the request and ask the student to submit a new one.')
                return redirect('review_schedule_revisions')
            apply_schedule(student, year, {item.period: item.course for item in items}, enrollments)
            revision.status = ScheduleRevision.Status.APPROVED
        else:
            revision.status = ScheduleRevision.Status.REJECTED
        revision.reviewed_by = request.user
        revision.reviewed_at = timezone.now()
        revision.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
        messages.success(request, f'Revision {revision.get_status_display().lower()}.')
        return redirect('review_schedule_revisions')
    return render(request, 'main/review_schedule_revisions.html', {
        'revisions': pending_schedule_revisions(),
    })


def pending_schedule_revisions():
    return ScheduleRevision.objects.filter(
        status=ScheduleRevision.Status.PENDING,
    ).select_related('schedule__student', 'schedule__school_year').prefetch_related(
        Prefetch('items', queryset=ScheduleRevisionItem.objects.select_related('course').order_by('period')),
        Prefetch(
            'schedule__student__enrollment_set',
            queryset=Enrollment.objects.filter(is_current=True).select_related('course'),
            to_attr='review_current_enrollments',
        ),
    ).order_by('submitted_at', 'pk')


@staff_required
def edit_student(request, pk):
    student = get_object_or_404(Student, pk=pk)
    form = StudentForm(request.POST or None, instance=student)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Student updated.')
        return redirect('admin_home')
    return render(request, 'main/edit_student.html', {'form': form, 'student': student})


@staff_required
@transaction.atomic
def create_student_login(request, pk):
    students = Student.objects
    if request.method == 'POST':
        students = students.select_for_update()
    student = get_object_or_404(students, pk=pk)
    if student.user_id:
        messages.error(request, 'This student already has a linked login.')
        return redirect('edit_student', pk=student.pk)
    form = StudentLoginForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        user = form.save(commit=False)
        user.is_staff = False
        user.is_superuser = False
        user.save()
        student.user = user
        student.save(update_fields=['user'])
        messages.success(request, 'Student login created and linked.')
        return redirect('admin_home')
    return render(request, 'main/create_student_login.html', {'form': form, 'student': student})


@login_required(login_url='login')
@require_POST
def evaluate_teacher(request, pk):
    enrollment = get_object_or_404(
        Enrollment.objects.select_related('course'),
        pk=pk, student__user=request.user,
    )
    year = get_object_or_404(SchoolYear, label=enrollment.school_year)
    opens = year.start_date + timedelta(days=ceil((year.end_date - year.start_date).days * 0.75))
    if timezone.localdate() < opens:
        messages.error(request, f'Evaluations open on {opens.isoformat()}.')
        return redirect('teacher_evaluations')
    evaluation = getattr(enrollment, 'evaluation', None)
    form = TeacherEvaluationForm(request.POST, instance=evaluation)
    if form.is_valid():
        result = form.save(commit=False)
        result.enrollment = enrollment
        result.save()
        messages.success(request, 'Teacher evaluation saved.')
    else:
        messages.error(request, 'Choose a valid teacher rating.')
    return redirect('teacher_evaluations')


def help_page(request):
    form = HelpForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        HelpRequest.objects.create(**data)
        recipients = set(
            get_user_model().objects.filter(is_staff=True, is_active=True)
            .exclude(email='').values_list('email', flat=True)
        ) | {email for _, email in settings.ADMINS}
        if recipients:
            send_mail(
                f'Help request from {data["name"]}',
                f'{data["email"]}\n\n{data["message"]}',
                None, sorted(recipients), fail_silently=True,
            )
        messages.success(request, 'Your help request was submitted.')
        return redirect('help')
    return render(request, 'main/help.html', {'form': form})


def save_admin_form(form, action):
    if not form.is_valid():
        return False
    if action != 'rollover':
        form.save()
        return True

    year = form.cleaned_data['start_year']
    try:
        with transaction.atomic():
            SchoolYear.objects.select_for_update().filter(label=f'{year}-{year + 1}').first()
            YearRollover.objects.create(start_year=year)
            Enrollment.objects.filter(
                school_year=f'{year}-{year + 1}', is_current=True
            ).update(is_current=False)
            Student.objects.filter(graduated=False, grade=12).update(graduated=True)
            Student.objects.filter(
                graduated=False, grade__gte=9, grade__lt=12
            ).update(grade=F('grade') + 1)
    except IntegrityError:
        if not YearRollover.objects.filter(start_year=year).exists():
            raise
        form.add_error('start_year', 'This school year has already been processed.')
        return False
    return True


@staff_required
def manage_enrollment(request):
    form = EnrollmentForm(request.POST if request.method == 'POST' else None, prefix='enrollment')
    if request.method == 'POST' and save_admin_form(form, 'enrollment'):
        messages.success(request, 'Enrollment added.')
        return redirect('manage_enrollment')
    return render(request, 'main/manage_enrollment.html', {'form': form})


@staff_required
def end_school_year(request):
    form = RolloverForm(request.POST if request.method == 'POST' else None, prefix='rollover')
    if request.method == 'POST' and save_admin_form(form, 'rollover'):
        messages.success(request, 'School year completed and students promoted.')
        return redirect('end_school_year')
    return render(request, 'main/end_school_year.html', {'form': form})


@user_passes_test(
    lambda user: user.is_active and user.is_staff, login_url='/login/admin/'
)
def admin_home(request):
    students = Student.objects.select_related('user').prefetch_related(
        Prefetch(
            'enrollment_set',
            queryset=Enrollment.objects.filter(is_current=True).select_related('course'),
            to_attr='current_classes',
        ),
        Prefetch(
            'enrollment_set',
            queryset=Enrollment.objects.filter(is_current=False).select_related('course'),
            to_attr='previous_classes',
        ),
    ).order_by('name', 'pk')
    forms = {
        'student': StudentForm(prefix='student'),
        'course': CourseForm(prefix='course'),
        'enrollment': EnrollmentForm(prefix='enrollment'),
        'rollover': RolloverForm(prefix='rollover'),
    }

    if request.method == 'POST':
        action = request.POST.get('action')
        if action not in forms:
            return render(request, 'main/admin_home.html', {
                'forms': forms,
                'students': students,
                'action_error': 'Unknown action.',
            }, status=400)
        form = type(forms[action])(request.POST, prefix=action)
        forms[action] = form
        if save_admin_form(form, action):
            message = ('School year completed and students promoted.' if action == 'rollover'
                       else f'{action.capitalize()} added.')
            messages.success(request, message)
            return redirect('admin_home')
        if action in ('enrollment', 'rollover'):
            template = 'main/manage_enrollment.html' if action == 'enrollment' else 'main/end_school_year.html'
            return render(request, template, {'form': form})

    return render(request, 'main/admin_home.html', {
        'forms': forms,
        'students': students,
    })


@staff_required
def help_requests(request):
    if request.method == 'POST':
        HelpRequest.objects.filter(pk=request.POST.get('request_id')).update(resolved=True)
        return redirect('help_requests')
    return render(request, 'main/help_requests.html', {
        'help_requests': HelpRequest.objects.all(),
    })
