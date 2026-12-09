<div align="center">
  <img width="30%" src="schedule-sultan.png" alt="Schedule Sultan calendar illustration">

  # **Schedule Sultan**

  ## **DESCRIPTION**
  Schedule Sultan is a Django web application that helps students choose classes
  and helps school administrators manage schedules, enrollments, and school years.

</div>

| COLOR PALETTE | DEMO |
| :---: | :---: |
| <img src="color-palette.png" width="30%" alt="Color palette: navy, dark navy, grey, and ink"> | Demo not available yet |

## **KEY FEATURES:**

- Students can select a class for each period, save their schedule, and request changes.
- Administrators can manage students, classes, enrollments, and school years, and review schedule changes.
- Students can view past schedules and submit teacher evaluations when available.
- An optional AI helper suggests classes based on student interests.
- A help form lets users submit requests to administrators.

The project is designed to make school scheduling easier for students and administrators.

## **HOW TO USE (Visual Studio Code)**

1. Open the `django-unit-project` folder in Visual Studio Code and open a terminal.
2. Create and activate a virtual environment using Python 3.13:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependencies and set up the database:

   ```powershell
   python -m pip install -r requirements.txt
   python manage.py migrate
   ```

4. Create an administrator account and start the development server:

   ```powershell
   python manage.py createsuperuser
   python manage.py runserver
   ```

5. Open `http://127.0.0.1:8000/`. Sign in as an administrator to set up a school year,
   classes, and students. In the administrator portal, choose **Edit student /
   link login**, then create a student login or select an existing active non-staff,
   non-superuser account. Give the login details to the student securely. Student
   logins cannot access the administrator portal or Django admin; access is
   controlled by the account's staff status.

To enable AI recommendations, set the `AI_API_KEY` environment variable before
starting the server. `AI_MODEL` and `AI_BASE_URL` can optionally be set for an
OpenAI-compatible service. Do not commit API keys.

To run the tests:

```powershell
python manage.py test class_track
```

The development settings are not intended for production deployment. Help
emails use the console backend, and meeting management is not available yet.
Development uses non-manifest static file storage, so tests and the development
server do not require `collectstatic`. With `DEBUG = False`, run
`python manage.py collectstatic` as part of deployment.

## **LICENSE**

No license has been specified for this project.
