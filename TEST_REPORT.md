# Build validation report

- Python source compilation: passed (`python -m compileall -q .`).
- Browser JavaScript syntax: passed (`node --check app/static/js/app.js`).
- Route registration audit: 128 unique API/page routes; no duplicate method/path declarations at the time of the check.
- API workflow tests: 14 passed in the isolated build harness, covering public pages, registration/approval, admin/member role separation, catalogue, member scoping, wishlist/review CRUD, contact enquiries, logout revocation, book issue/return, QR generation, reservation queue/claim, member preferences/reading goals, analytics, inventory and settings.
- Dependency caveat: the build container could not reach the package index and did not have `python-jose` or `passlib` installed. The 14-test run therefore used temporary local test-only substitutes for JWT and password hashing. Those substitutes are outside the delivered project and are not used by the application. Install the pinned dependencies from `requirements.txt` and rerun `python -m pytest -q` to validate the real JWT/bcrypt libraries.
- FastAPI currently emits deprecation warnings for event hooks and Python emits `datetime.utcnow()` deprecation warnings; these are warnings, not syntax failures.
