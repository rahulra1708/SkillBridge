# SkillBridge — Student Skills & Internship Portal

A Flask + SQLite college project. This repaired version preserves the existing SkillBridge interface, student accounts, profiles, resume uploads, internship tracker, course resources, progress tracking, and SQLite database.

## Included features

### Student
- Register, log in, and log out
- Maintain a profile with course, skills, bio, and resume upload
- Browse verified and open internships
- Search internships by keyword, domain, and work mode
- Save opportunities to the student dashboard
- Browse learning resources and mark courses complete

### Admin
- Admin-only dashboard and content management
- Add internship submissions (new listings start as **Pending**)
- Review the employer's official source before verification
- Verify and publish, reject, close, and reopen internship listings
- Add learning resources
- View student, application, listing, and course counts

**Important:** Admin verification is a manual review workflow. The application checks that an official-source URL is a valid HTTP/HTTPS URL, but it does not independently prove that a company or vacancy is genuine. The administrator must inspect the source and listing before publishing.

## Requirements

- Python 3.10 or newer
- Visual Studio Code
- VS Code Python extension
- Internet connection for installing Flask the first time

## Run in VS Code (Windows)

1. Extract `SkillBridge_College_Project.zip` to a normal folder, for example `Documents\SkillBridge_College_Project`.
2. Open VS Code.
3. Select **File → Open Folder** and choose the extracted `SkillBridge_College_Project` folder (the folder containing `app.py`).
4. Open **Terminal → New Terminal**.
5. Check Python is available:

   ```powershell
   python --version
   ```

6. Create a virtual environment:

   ```powershell
   python -m venv .venv
   ```

7. Activate it in PowerShell:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use Command Prompt in VS Code and run:

   ```cmd
   .venv\Scripts\activate.bat
   ```

8. Install Flask:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

9. Start the website:

   ```powershell
   python app.py
   ```

10. Open this address in your browser:

    **http://127.0.0.1:5000**

11. To stop the server, return to the VS Code terminal and press **Ctrl + C**.

## Admin login

- Email: `admin@skillbridge.local`
- Password: `Admin@123`

The supplied SQLite database already contains the admin account and existing student records. The app creates missing tables/columns and sample content when it starts. If you replace or delete `skillbridge.db`, the app creates a fresh database and the demo admin account on next start.

## How to verify an internship

1. Log in using the admin account above.
2. Open **Admin** from the navigation bar.
3. Find a submission in **Pending internships**.
4. Open the official company careers/source page and check the role details.
5. Enter or confirm the official source URL in the review form.
6. Click **Verify & publish**.
7. The listing will then appear in the public internship directory. Use **Close listing** to hide it when it is no longer available.

The six preloaded sample listings are deliberately left pending. Their original application URLs are demo placeholders; do not publish them as genuine vacancies. Supply and review a real official source first.

## Project structure

```text
SkillBridge_College_Project/
├── app.py
├── skillbridge.db
├── requirements.txt
├── README.md
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html
│   ├── profile.html
│   ├── internships.html
│   ├── internship_detail.html
│   ├── courses.html
│   ├── admin.html
│   └── 404.html
└── static/
    ├── style.css
    ├── app.js
    └── uploads/
```

## Troubleshooting

- **`python` is not recognized:** install Python and select **Add Python to PATH** in the installer, then restart VS Code.
- **`No module named flask`:** activate `.venv` and run `pip install -r requirements.txt`.
- **Port 5000 is already in use:** close the other local Flask process, or change the port in the final `app.run(...)` line of `app.py`.
- **Admin page redirects to the dashboard:** log out and sign in again with the admin account.
- **Internship list is empty:** this is expected until at least one pending listing has been checked and verified by the admin.

## Before public deployment

This is a college-project prototype. Set a strong random `SECRET_KEY` environment variable, change the demo admin password, disable Flask debug mode, configure HTTPS, add CSRF protection and review upload/storage security before exposing it publicly. The default settings are intended for local demonstration only.


## Automatic internship and course publishing

The project now includes an admin-only Automation Center at `/admin/automation`. Start the site with `python app.py`, sign in as an administrator, and open **Automation Center**. Add RSS/Atom feed URLs supplied by official employers, course providers, or platforms that permit automated feed use. Select the correct content type and confirm the source is official/permitted before enabling trusted auto-publishing.

- Enabled, trusted feeds are checked every six hours while the Flask process is running.
- Use **Sync all feeds now** to test a feed immediately.
- Repeated feed entries are detected and not inserted again.
- Paused or untrusted feeds are not published.
- Sync results and errors appear in the Automation Center.

Install the updated dependencies with `python -m pip install -r requirements.txt`. The scheduler runs in the same process as this development server; for production, use a persistent app process or a dedicated scheduled worker. The collector supports RSS/Atom feeds, not arbitrary scraping of websites. Use only sources whose terms permit automated collection. A feed's presence does not independently prove that a job/course is genuine; add only sources you trust.
