# Smart Library requirement coverage matrix

This matrix maps the supplied project outline to implemented application areas. The API paths below are relative to `/api` unless stated otherwise.

## Public website and authentication

| Requirement | Implementation |
|---|---|
| Premium landing page and featured books | `/`, featured/trending/book-of-week discovery APIs |
| About and contact | `/about`, `/contact`, `POST /contact` |
| Explore catalogue and book details | `/books`, `/books/{id}`, `GET /books`, `GET /books/{id}` |
| Separate admin/member login | `/admin/login`, `/user/login`, `/api/auth/login` |
| Registration and approval | `/register`, `/auth/register`, admin user actions |
| JWT, password hashing, role checks | `app/security.py`; protected admin/member API dependencies |
| Logout, expiry, revocation and login throttling | `/auth/logout`, JWT expiry, revoked-token table, login-attempt throttling |
| Password recovery | `/auth/password-reset/request`, `/auth/password-reset/confirm`; SMTP optional |

## Administrator portal

| Requirement | Implementation |
|---|---|
| Dashboard totals, activities and popular books | `/admin`, `/admin/dashboard` |
| Add/edit/archive books and cover images | `/admin/books`, `/admin/books/{id}`, `/admin/books/{id}/cover` |
| ISBN, publisher, year, price, purchase link, genre and copy tracking | Book and BookCopy models; admin book APIs |
| Categories, genres and subcategories | `/admin/categories`, `/admin/categories/tree`; parent category support and Book.genre |
| Member approvals, reject, suspend, activate, edit, deactivate | `/admin/users`, `/admin/users/{id}`, `/admin/users/{id}/{action}` |
| Member activity, history, fines and reservations | `/admin/users/{id}/activity` |
| Admin password reset | `/admin/users/{id}/reset-password` |
| Issue/reject/return and due dates | `/admin/loans`, `/admin/loans/{id}/issue`, `/reject`, `/return` |
| Extension approval/rejection | `/admin/loans/{id}/extension/{action}` |
| Return condition, damaged/lost and replacement charges | `/admin/loans/{id}/return`, `/admin/returns/{id}/replacement-charge` |
| Reservations, queue, expiry and promotion | `/admin/reservations`, `/admin/reservations/{id}/{action}`, reservation claim/expiry APIs |
| Fine rate, payment notes and waivers | Admin settings and `/admin/fines`, `/admin/fines/{id}` |
| Reports and analytics | `/reports/summary`, `/admin/analytics/*`, `/admin/reports/*` |
| CSV exports | `/reports/export.csv`, `/admin/reports/inventory.csv`, `/fines.csv`, `/reservations.csv`, `/registrations.csv` |
| Announcements and individual notifications | `/admin/announcements`, `/admin/notifications/{user_id}` |
| Library settings and admin profile | `/admin/settings/all`, `/admin/me`, `/admin/me/password` |
| Audit logs | `/admin/audit-logs` |
| QR/barcode copy identification | `/admin/copies`, `/books/copies/{copy_id}/qr`, `/admin/copies/scan` |
| Inventory alerts | `/admin/inventory-alerts`, `/admin/inventory-alerts/check`, hourly/daily maintenance |
| Contact enquiry handling | `/admin/contact-enquiries`, `/admin/contact-enquiries/{id}/{action}` |
| Review moderation | `/admin/review-reports`, `/admin/review-reports/{id}/{action}` |

## Member portal

| Requirement | Implementation |
|---|---|
| Member dashboard, due dates, overdue and notifications | `/user`, `/user/dashboard` |
| Search/filter/sort catalogue | `/books`, `/api/books` |
| Book details, availability, ratings and external buying link | `/books/{id}`, `/api/books/{id}` |
| Borrow request and borrowing history | `/loans`, `/loans/my` |
| Extension request | `/loans/{id}/extend` (admin approval required) |
| Reservation queue, cancel and claim | `/reservations`, `/reservations/my`, `/reservations/{id}/claim` |
| Wishlist and availability | `/wishlist`, `/wishlist/{book_id}` |
| Ratings/reviews, edit/delete/report | `/reviews/{book_id}`, `/reviews/{review_id}`, `/reviews/{review_id}/report`, `/users/me/reviews` |
| Notifications and read status | `/notifications`, `/notifications/{id}/read` |
| Reading goals monthly/yearly | `/reading-goals`, `/reading-goals/periods` |
| Completed reading and history | `/reading-goals/complete/{book_id}`, `/users/me/reading-history` |
| Reading statistics and streaks | `/reading/stats` |
| Recommendations | `/recommendations` |
| Recently viewed | `/books/{id}/view`, `/users/me/recently-viewed` |
| Profile, image and password | `/users/me`, `/users/me/profile-image`, `/users/me/password` |
| Notification/theme preferences | `/users/me/preferences` |
| Personal fine history | `/users/me/fines` |
| FAQ library assistant | `/chatbot` |

## Premium extras and engineering

| Requirement | Implementation |
|---|---|
| Smart recommendations | Category scoring from borrow history, wishlist, ratings and preferred categories |
| Reading streak | Consecutive completion-day calculation in `/reading/stats` |
| QR code identification | QR PNG per BookCopy; barcode scan workflow for issue/return |
| Availability alerts | Reservation queue promotion and in-app/email notifications |
| Inventory alerts | Configurable low-stock threshold and scheduled notifications |
| Recently viewed, trending, featured and book of week | `/users/me/recently-viewed`, `/discover/trending`, `/discover/featured`, `/discover/book-of-week` |
| Dark/light theme | Member preference and CSS theme variables |
| Email notifications | SMTP-configured delivery; in-app notifications remain available without SMTP |
| Automatic overdue detection | Hourly scheduler with daily idempotent job marker; updates overdue fines and reminders |
| Responsive UI | Responsive CSS breakpoints for mobile/tablet/desktop |
| FastAPI, Pydantic, SQLite, SQLAlchemy | `app/main.py`, `app/models.py`, `app/database.py` |
| Logging | `logs/smart_library.log` and audit logs |
| Pytest/HTTPX | `tests/` |
| API documentation | `/docs` and `/openapi.json` |
| Sample data | Startup seed: categories, sample titles and copies |
| Environment configuration | `.env.example`, `app/config.py` |
| Backup, restore and reset | `scripts/backup_database.py`, `restore_database.py`, `reset_database.py` |

## Integration boundaries

- SMTP is optional and must be configured by the operator for outbound email.
- Online payment processing is not included; administrators can record external payment or waive a fine.
- The FAQ assistant is rule-based, not a connected LLM.
- QR scanning uses scanner/barcode input in the admin form; camera-based scanning is not included.
- The provided development administrator is for local setup only and must be changed before deployment.
