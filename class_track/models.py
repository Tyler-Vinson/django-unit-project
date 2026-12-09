from typing import TYPE_CHECKING

from django.db import models
from django.conf import settings
from django.db.models import Q

# Django creates foreign-key IDs and choice display methods dynamically.
# Create your models here.
class Student(models.Model):
    if TYPE_CHECKING:
        user_id: int | None

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='student_profile',
    )
    name = models.CharField(max_length=100)
    grade = models.PositiveSmallIntegerField(
        choices=[(grade, str(grade)) for grade in range(9, 13)]
    )
    graduated = models.BooleanField(default=False)

    def __str__(self):
        return self.name
class Course(models.Model):
    name = models.CharField(max_length=100)
    teacher = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    period = models.PositiveSmallIntegerField(null=True, blank=True)
    archived = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class Enrollment(models.Model):
    if TYPE_CHECKING:
        course_id: int

    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    course = models.ForeignKey(Course, on_delete=models.PROTECT)
    school_year = models.CharField(max_length=9, help_text='Example: 2026-2027')
    is_current = models.BooleanField(default=True)
    dropped = models.BooleanField(default=False)


class YearRollover(models.Model):
    start_year = models.PositiveSmallIntegerField(unique=True)


class SchoolYear(models.Model):
    label = models.CharField(max_length=9, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()
    period_count = models.PositiveSmallIntegerField()
    is_current = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['is_current'], condition=Q(is_current=True),
                name='one_current_school_year',
            ),
        ]

    def __str__(self):
        return self.label


class TeacherEvaluation(models.Model):
    class Rating(models.TextChoices):
        POSITIVE = 'green', 'Positive'
        NEUTRAL = 'yellow', 'Neutral'
        NEGATIVE = 'red', 'Negative'

    enrollment = models.OneToOneField(
        Enrollment, on_delete=models.CASCADE, related_name='evaluation',
    )
    rating = models.CharField(max_length=6, choices=Rating.choices)


class ScheduleLock(models.Model):
    if TYPE_CHECKING:
        student_id: int
        school_year_id: int

    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    school_year = models.ForeignKey(SchoolYear, on_delete=models.PROTECT)
    locked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('student', 'school_year'), name='unique_student_year_lock'),
        ]


class ScheduleRevision(models.Model):
    if TYPE_CHECKING:
        def get_status_display(self) -> str: ...

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    schedule = models.ForeignKey(ScheduleLock, on_delete=models.CASCADE, related_name='revisions')
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    base_enrollment_ids = models.JSONField()
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=('schedule',), condition=Q(status='pending'), name='one_pending_schedule_revision',
            ),
        ]


class ScheduleRevisionItem(models.Model):
    if TYPE_CHECKING:
        course_id: int

    revision = models.ForeignKey(ScheduleRevision, on_delete=models.CASCADE, related_name='items')
    period = models.PositiveSmallIntegerField()
    course = models.ForeignKey(Course, on_delete=models.PROTECT)
    course_name = models.CharField(max_length=100)
    teacher_name = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('revision', 'period'), name='unique_revision_period'),
            models.UniqueConstraint(fields=('revision', 'course'), name='unique_revision_course'),
        ]

class HelpRequest(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField()
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    resolved = models.BooleanField(default=False)

    class Meta:
        ordering = ['resolved', '-created_at']
