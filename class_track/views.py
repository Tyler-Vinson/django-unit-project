from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db import IntegrityError, transaction
from django.db.models import F, Prefetch
from django.shortcuts import redirect, render

from .forms import CourseForm, EnrollmentForm, HelpForm, RolloverForm, StudentForm
from .models import Course, Enrollment, Student, YearRollover
from django.core.mail import mail_admins


def student_home(request):
    return render(request, 'main/student_home.html', {
        'slots': range(9),
        'courses': Course.objects.order_by('name'),
    })


def help_page(request):
    form = HelpForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        mail_admins(
            f'Help request from {data["name"]}',
            f'{data["email"]}\n\n{data["message"]}',
        )
        messages.success(request, 'Your help request was submitted.')
        return redirect('help')
    return render(request, 'main/help.html', {'form': form})


@user_passes_test(
    lambda user: user.is_active and user.is_staff, login_url='/login/admin/'
)
def admin_home(request):
    students = Student.objects.prefetch_related(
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
        if form.is_valid():
            if action == 'rollover':
                year = form.cleaned_data['start_year']
                try:
                    with transaction.atomic():
                        YearRollover.objects.create(start_year=year)
                        Enrollment.objects.filter(
                            school_year=f'{year}-{year + 1}', is_current=True
                        ).update(is_current=False)
                        Student.objects.filter(graduated=False, grade=12).update(
                            graduated=True
                        )
                        Student.objects.filter(
                            graduated=False, grade__gte=9, grade__lt=12
                        ).update(grade=F('grade') + 1)
                except IntegrityError:
                    if not YearRollover.objects.filter(start_year=year).exists():
                        raise
                    form.add_error('start_year', 'This school year has already been processed.')
                else:
                    messages.success(request, 'School year completed and students promoted.')
                    return redirect('admin_home')
            else:
                form.save()
                messages.success(request, f'{action.capitalize()} added.')
                return redirect('admin_home')

    return render(request, 'main/admin_home.html', {
        'forms': forms,
        'students': students,
    })
