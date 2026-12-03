from django.db import models

# Create your models here.
class Student(models.Model):
    name = models.CharField(max_length=100)
    grade = models.PositiveSmallIntegerField(
        choices=[(grade, str(grade)) for grade in range(9, 13)]
    )
    graduated = models.BooleanField(default=False)

    def __str__(self):
        return self.name
class Course(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Enrollment(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    course = models.ForeignKey(Course, on_delete=models.PROTECT)
    school_year = models.CharField(max_length=9, help_text='Example: 2026-2027')
    is_current = models.BooleanField(default=True)


class YearRollover(models.Model):
    start_year = models.PositiveSmallIntegerField(unique=True)