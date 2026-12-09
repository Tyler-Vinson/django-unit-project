from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.validators import RegexValidator

from .models import Course, Enrollment, SchoolYear, Student, TeacherEvaluation, YearRollover


class StudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ('name', 'grade', 'user')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['user'].queryset = get_user_model().objects.filter(
            is_active=True, is_staff=False, is_superuser=False
        ).order_by('username')
        self.fields['user'].help_text = 'Optionally link an existing student login.'


class StudentLoginForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ('username',)


class HelpForm(forms.Form):
    name = forms.CharField(max_length=100)
    email = forms.EmailField()
    message = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}))


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ('name',)


class ClassManagementForm(forms.ModelForm):
    teacher = forms.CharField(max_length=100)
    period = forms.IntegerField(min_value=1)

    class Meta:
        model = Course
        fields = ('name', 'teacher', 'period', 'description')

    def clean_teacher(self):
        teacher = self.cleaned_data['teacher']
        if (
            self.instance.pk and self.instance.teacher
            and self.instance.teacher != teacher
            and Enrollment.objects.filter(course=self.instance).exists()
        ):
            raise forms.ValidationError(
                'This class has enrollments. Archive it and add a new class for a different teacher.'
            )
        return teacher

    def clean_period(self):
        period = self.cleaned_data['period']
        year = SchoolYear.objects.filter(is_current=True).first()
        if not year:
            raise forms.ValidationError('Set a current school year first.')
        if period > year.period_count:
            raise forms.ValidationError(
                f'The period must be between 1 and {year.period_count}.'
            )
        if self.instance.pk and self.instance.period is not None and self.instance.period != period and Enrollment.objects.filter(
            course=self.instance, is_current=True, school_year=year.label
        ).exists():
            raise forms.ValidationError(
                'This class has current enrollments; remove them before changing its period.'
            )
        return period


class SchoolYearForm(forms.ModelForm):
    label = forms.CharField(
        max_length=9,
        validators=[RegexValidator(r'^\d{4}-\d{4}$', 'Use the format YYYY-YYYY.')],
    )
    period_count = forms.IntegerField(min_value=1, max_value=40)

    class Meta:
        model = SchoolYear
        fields = ('label', 'start_date', 'end_date', 'period_count')
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def clean_label(self):
        label = self.cleaned_data['label']
        if int(label[5:]) != int(label[:4]) + 1:
            raise forms.ValidationError('The end year must follow the start year.')
        if YearRollover.objects.filter(start_year=int(label[:4])).exists():
            raise forms.ValidationError('This school year has already ended.')
        return label

    def clean(self):
        data = super().clean()
        start, end = data.get('start_date'), data.get('end_date')
        label, count = data.get('label'), data.get('period_count')
        if start and end and end <= start:
            self.add_error('end_date', 'The end date must be after the start date.')
        if start and end and label and (
            start.year != int(label[:4]) or end.year != int(label[5:])
        ):
            self.add_error('label', 'The label must match the start and end date years.')
        if count and Course.objects.filter(archived=False, period__gt=count).exists():
            self.add_error('period_count', 'An active class uses a higher period.')
        return data


class TeacherEvaluationForm(forms.ModelForm):
    class Meta:
        model = TeacherEvaluation
        fields = ('rating',)
        widgets = {'rating': forms.RadioSelect}


class EnrollmentForm(forms.ModelForm):
    school_year = forms.CharField(
        max_length=9,
        help_text='Example: 2026-2027',
        validators=[RegexValidator(r'^\d{4}-\d{4}$', 'Use the format YYYY-YYYY.')],
    )

    class Meta:
        model = Enrollment
        fields = ('student', 'course', 'school_year', 'is_current')

    def clean_school_year(self):
        year = self.cleaned_data['school_year']
        if int(year[5:]) != int(year[:4]) + 1:
            raise forms.ValidationError('The end year must follow the start year.')
        return year

    def clean(self):
        cleaned_data = super().clean()
        student = cleaned_data.get('student')
        year = cleaned_data.get('school_year')
        if cleaned_data.get('is_current'):
            if student and student.graduated:
                self.add_error('student', 'Graduated students cannot have current classes.')
            if year and YearRollover.objects.filter(start_year=int(year[:4])).exists():
                self.add_error('school_year', 'This school year has already ended.')
        return cleaned_data


class RolloverForm(forms.Form):
    start_year = forms.IntegerField(
        label='Starting year of the school year ending',
        min_value=1900,
        max_value=9998,
        help_text='For 2026-2027, enter 2026.',
    )
    confirm = forms.BooleanField(
        label='I confirm that this school year has ended and students should be promoted.'
    )

    def clean_start_year(self):
        year = self.cleaned_data['start_year']
        latest = YearRollover.objects.order_by('-start_year').first()
        if latest and year != latest.start_year + 1:
            raise forms.ValidationError(
                f'The next rollover must be for {latest.start_year + 1}.'
            )
        return year
