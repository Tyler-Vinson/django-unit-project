from django import forms
from django.core.validators import RegexValidator

from .models import Course, Enrollment, Student, YearRollover


class StudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ('name', 'grade')


class HelpForm(forms.Form):
    name = forms.CharField(max_length=100)
    email = forms.EmailField()
    message = forms.CharField(widget=forms.Textarea(attrs={'rows': 4}))


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ('name',)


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
