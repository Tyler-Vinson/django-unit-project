"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth import views as auth_views
from django.urls import path, include
from django.views.generic import TemplateView
from class_track import views

urlpatterns = [
    path(
        '',
        TemplateView.as_view(template_name='main/choose_login.html'),
        name='login_choice',
    ),
    path('admin/', admin.site.urls),
    path(
        'student/',
        views.student_home,
        name='student_home',
    ),
    path('admin-portal/help-requests/', views.help_requests, name='help_requests'),
    path('student/schedule/recommend/', views.recommend_schedule, name='recommend_schedule'),
    path('help/', views.help_page, name='help'),
    path('admin-portal/classes/', views.manage_classes, name='manage_classes'),
    path('admin-portal/enrollments/', views.manage_enrollment, name='manage_enrollment'),
    path('admin-portal/school-year/', views.school_year_settings, name='school_year_settings'),
    path('admin-portal/end-school-year/', views.end_school_year, name='end_school_year'),
    path('admin-portal/meetings/', views.meetings, name='meetings'),
    path('admin-portal/revisions/', views.review_schedule_revisions, name='review_schedule_revisions'),
    path('admin-portal/students/<int:pk>/edit/', views.edit_student, name='edit_student'),
    path('admin-portal/students/<int:pk>/login/', views.create_student_login, name='create_student_login'),
    path('student/schedule/revision/', views.request_schedule_revision, name='request_schedule_revision'),
    path('student/evaluations/', views.teacher_evaluations, name='teacher_evaluations'),
    path('student/past-schedules/', views.past_schedules, name='past_schedules'),
    path('student/evaluations/<int:pk>/', views.evaluate_teacher, name='evaluate_teacher'),
    path(
        'admin-portal/',
        views.admin_home,
        name='admin_home',
    ),
    path(
        'login/admin/',
        auth_views.LoginView.as_view(
            authentication_form=AdminAuthenticationForm,
            extra_context={'heading': 'Admin login'},
            next_page='/admin-portal/',
        ),
        name='admin_login',
    ),
    path('', include("django.contrib.auth.urls")),
]
