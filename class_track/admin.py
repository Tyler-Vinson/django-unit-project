from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import Course, Enrollment, Student


class EnrollmentInline(admin.TabularInline):
    model = Enrollment
    extra = 0


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ('name', 'grade', 'graduated')
    list_filter = ('grade', 'graduated')
    inlines = [EnrollmentInline]


admin.site.register(Course)