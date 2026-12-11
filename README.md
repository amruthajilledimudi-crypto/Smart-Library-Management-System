\# Smart Library Management System



A full-stack Library Management System built using \*\*Python, FastAPI, HTML, CSS, JavaScript, SQLite, SQLAlchemy, Pydantic, JWT, Pytest and Logging\*\*.



The application provides a complete library management platform with a public website and separate Administrator and Member portals. It simplifies book management, borrowing, reservations, member management and library operations.



\## 1. Features and Functionalities



\### Public Website

\- Responsive homepage with featured books and trending collections.

\- About and Contact pages.

\- Browse the complete book catalogue.

\- Search books by title, author and ISBN.

\- Filter books by category, genre and availability.

\- Sort books by newest, title and popularity.

\- View detailed book information.

\- Book covers, descriptions, publisher details and ratings.

\- External book purchasing links.

\- Separate Admin and Member login pages.

\- Member registration.



\### Admin Portal



\- Admin dashboard with library statistics.

\- Add, edit and archive books.

\- Upload book cover images.

\- Manage book categories and genres.

\- Manage book inventory and physical copies.

\- Generate unique book copy barcodes and QR codes.

\- Search, approve and manage members.

\- Suspend and activate member accounts.

\- Issue and return books.

\- Reject borrowing requests.

\- Manage book reservations.

\- Approve or reject borrowing extensions.

\- Track overdue books and fines.

\- Configure library fines.

\- Manage paid, unpaid and waived fines.

\- Export reports to CSV.

\- Send announcements and notifications.

\- Manage contact enquiries.

\- View audit logs and library reports.

\- Manage administrator profile and settings.



\### Member Portal



\- Member registration and login.

\- Personal dashboard.

\- Browse and search available books.

\- View book details and availability.

\- Borrow books and make reservations.

\- Track reservation queue positions.

\- View borrowing history.

\- Request borrowing extensions.

\- Cancel or claim reservations.

\- Add books to wishlist.

\- View external book purchasing links.

\- Rate and review books.

\- Edit and delete personal reviews.

\- Report inappropriate reviews.

\- Receive notifications.

\- Set monthly and yearly reading goals.

\- Track reading statistics and streaks.

\- Get book recommendations based on reading activity and preferences.

\- View recently visited books.

\- Update profile information and profile image.

\- Change password and theme preferences.



\### Security and Backend Features



\- FastAPI REST API development.

\- JWT-based authentication.

\- Password hashing using bcrypt.

\- Role-based access control.

\- Admin and Member authorization.

\- HTTP-only browser cookies.

\- Bearer token API authentication.

\- Token expiry and revocation.

\- Login throttling.

\- Pydantic data validation.

\- SQLAlchemy ORM.

\- SQLite database management.

\- Python logging.

\- Swagger/OpenAPI documentation.

\- Health check endpoint.

\- Scheduled library maintenance tasks.

\- Automated overdue fine calculations.

\- Due-date reminders.

\- Reservation expiry and queue management.

\- Low-stock notifications.

\- Database backup and restore functionality.



\### Testing



\- Pytest-based testing.

\- HTTPX API testing.

\- Authentication testing.

\- Role-based access testing.

\- Member data validation.

\- Book catalogue testing.

\- Wishlist testing.

\- Review testing.

\- Contact form testing.

\- Logout testing.



\## 2. Technologies Used



| Technology | Purpose |

|---|---|

| Python | Backend programming |

| FastAPI | REST API development |

| SQLite | Database |

| SQLAlchemy | Database ORM |

| Pydantic | Data validation |

| JWT | Authentication |

| HTML | Frontend structure |

| CSS | Frontend styling |

| JavaScript | Frontend functionality |

| Pytest | Testing |

| HTTPX | API testing |

| Logging | Application monitoring |



\## 3. Requirements



\- Python 3.11 or 3.12 recommended.

\- Visual Studio Code recommended.

\- Internet connection for initial dependency installation.



\## 4. Installation and Setup



\### Step 1: Clone the Repository



```bash

git clone https://github.com/amruthajilledimudi-crypto/Smart-Library-Management-System.git

```



\### Step 2: Open the Project Folder



```bash

cd Smart-Library-Management-System

```



\### Step 3: Create a Virtual Environment



```bash

py -3.11 -m venv .venv

```



\### Step 4: Activate Virtual Environment



```bash

.venv\\Scripts\\Activate.ps1

```



If PowerShell blocks activation for the current terminal:



```powershell

Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

.venv\\Scripts\\Activate.ps1

```



\### Step 5: Install Dependencies



```bash

python -m pip install --upgrade pip

pip install -r requirements.txt

```



\### Step 6: Configure Environment Variables



Copy the example environment file:



```powershell

Copy-Item .env.example .env

```



Edit the `.env` file before running the application.



\- Replace the SECRET\_KEY with a strong random value.

\- Keep COOKIE\_SECURE=false for local HTTP development.

\- Set COOKIE\_SECURE=true when deployed behind HTTPS.

\- Configure SMTP settings to enable email notifications and password-reset delivery.



\## 5. Running the Application



Start the application using:



```bash

python run.py

```



Open the following URLs in your browser:



| Page | URL |

|---|---|

| Main Website | http://127.0.0.1:8000 |

| API Documentation | http://127.0.0.1:8000/docs |

| Health Check | http://127.0.0.1:8000/health |

| Admin Login | http://127.0.0.1:8000/admin/login |

| Member Login | http://127.0.0.1:8000/user/login |

| Member Registration | http://127.0.0.1:8000/register |



\### Admin Account



The application seeds a local development administrator on its first run.



For security, change the default administrator password immediately after the first login. Never use development credentials in a public deployment.



To create another administrator, run:



```bash

python scripts/create\_admin.py

```



Members can register through the registration page. An administrator must approve their accounts before they can borrow books.



\## 6. Running Tests



Execute the test suite using:



```bash

pytest -q

```



The project uses a separate test database:



```text

data/test\_library.db

```



The test database is separate from the main application database.



The project includes Pytest and HTTPX tests covering authentication, authorization, public pages, member data, book catalogue, wishlist, reviews, contact functionality and logout.



Run the tests after installing the actual project dependencies to verify the application in your environment.



\## 7. Database Management



The application uses SQLite for storing library information.



Important directories:



\- `data/library.db` – Main application database.

\- `data/backups/` – Database backups.

\- `logs/smart\_library.log` – Application logs.

\- `app/static/uploads/` – Uploaded images.



\### Database Backup



```bash

python scripts/backup\_database.py

```



\### Database Restore



```bash

python scripts/restore\_database.py

```



The restore script asks for the backup path and confirmation and creates a safety copy before restoring.



\### Database Reset



```bash

python scripts/reset\_database.py

```



The reset operation permanently deletes current database data after explicit confirmation.



\## 8. Important Notes



\- Email notifications require SMTP configuration.

\- In-app notifications work without SMTP.

\- Fine payments are recorded manually by administrators. No online payment gateway is integrated.

\- The library assistant is a rule-based FAQ and catalogue helper, not a generative AI integration.

\- QR codes are generated for individual physical book copies.

\- The admin scanning form supports barcode scanner keyboard input. A camera-based scanning interface is not included.

\- Account deletion uses soft deactivation to preserve borrowing, fine and audit history.

\- Password-reset tokens are not returned by the reset-request API. Without SMTP, local development operators can retrieve them from application logs.

\- SQLite is suitable for local and academic projects. Production deployment should use a managed database, HTTPS, secure secret management and off-site backups.



\## 9. Project Folder Structure



```text

smart\_library/

│

├── app/

│   ├── main.py

│   ├── config.py

│   ├── database.py

│   ├── models.py

│   ├── security.py

│   │

│   ├── templates/

│   │   ├── admin/

│   │   ├── user/

│   │   ├── home.html

│   │   ├── about.html

│   │   ├── books.html

│   │   ├── book\_detail.html

│   │   ├── login.html

│   │   ├── register.html

│   │   └── contact.html

│   │

│   └── static/

│       ├── css/

│       ├── js/

│       └── uploads/

│

├── scripts/

│   ├── create\_admin.py

│   ├── seed\_database.py

│   ├── backup\_database.py

│   ├── restore\_database.py

│   └── reset\_database.py

│

├── tests/

│   ├── conftest.py

│   └── test\_system.py

│

├── data/

│   └── backups/

│

├── logs/

│

├── requirements.txt

├── .env.example

├── FEATURE\_MATRIX.md

├── TEST\_REPORT.md

├── RESET\_CHECKLIST.md

├── README.md

└── run.py

```



\## 10. Project Objective



The main objective of the Smart Library Management System is to provide a digital solution for managing library operations efficiently.



It helps administrators manage books, members, borrowing activities and reservations while allowing members to explore books, borrow titles, maintain reading histories and receive personalized recommendations.



The project demonstrates practical implementation of Python backend development, REST APIs, database management, authentication, frontend development, validation, logging and automated testing.



\---



\*\*Technologies:\*\* Python | FastAPI | SQLite | SQLAlchemy | Pydantic | JWT | Pytest | HTML | CSS | JavaScript

