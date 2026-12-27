# Unify TdW, SmS and PT on main: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One `main` branch that contains all three modules, so switching modules means pressing a button in the admin panel, not switching branches.

**Architecture:** Two pull requests. PR 1 brings the rest of `pt-module` (which already contains all of TdW) into `main` and has no conflicts. PR 2 merges `sms-module` on a separate branch, where all conflicts are resolved once and tested before review.

**Tech Stack:** Python 3.12, Flask, Flask-SQLAlchemy, SQLite, `unittest`

**Spec:** none; the request and the branch state below are the source.

## Where things stand (2026-12-27)

| Branch | Not yet in `main` | Conflicts | What to do |
|---|---|---|---|
| `tdw-module` | 0 commits | none | Nothing to merge, delete at the end |
| `pt-module` | 17 commits | none | PR 1 |
| `sms-module` | 58 commits | 16 files with `pt-module` | PR 2 |
| `claude/elegant-ellis-e9f49d` | 1 commit, already in `pt-module` | none | Delete at the end |

`sms-module` split off in spring 2025, before PT existed. Both branches then changed the same shared files (login, admin views, models, styles).

## Global Constraints

- Merge both PRs with **"Create a merge commit"**. Squash or rebase would make git forget that the branches were merged, and the same conflicts would come back.
- Do not rebase `sms-module`: that replays 58 commits and can raise the same conflicts many times.
- No new work on `pt-module` or `sms-module` once PR 2 is open.
- No student names in the database or in exports saved on the server. The versions chosen below follow this. The TdW and PT uploads themselves still stay on the server as `workbook.xlsx`; only SmS reads its upload purely in RAM. Changing that is a separate PR after this plan.
- Tests: `python -m unittest discover tests`, run from the repository root.

## Review Focus

1. A TdW admin URL that moved: `/admin/tdw/panel` must still work and `/tdw/panel` must stay a 404 (Task 2).
2. Wrong login code for each module: message shown, nobody logged in (Task 2).
3. An admin on one panel must reach the other two (Task 2).
4. An existing server database without SmS tables: the app starts, adds them and keeps the old data (Task 3).
5. `SECRET_KEY` missing on the server: the app must not run with a key that is public on GitHub (Task 2).

---

### Task 1: PR 1, `pt-module` into `main`

**Files:**
- Delete: `src/app/data/pt/downloads/PT_Raum_Listen.pdf`, `src/app/data/pt/downloads/PT_Schüler_Stundenpläne.pdf`
- Modify: `.gitignore`

The PDFs list 80 students, but only made-up test data (confirmed on 2026-12-27), so the git history does not need cleaning.

- [x] **Step 1:** Confirm that the names in both PDFs are made up.
- [x] **Step 2:** `git rm` both PDFs and add `*.pdf` to `.gitignore`. The PT exports create a missing `downloads` folder themselves. The TdW upload does not create `data/tdw/uploads`, so make sure that folder exists on the server.
- [ ] **Step 3:** Run the tests. Expected: `Ran 76 tests`, `OK (skipped=1)`. The skipped test needs SmS.
- [ ] **Step 4:** Commit, push, and open the PR `pt-module` → `main`. Review it and merge with a merge commit.

PR 2 can be prepared while PR 1 is in review: start its branch from `pt-module` instead of `main`.

### Task 2: Merge `sms-module` on its own branch

**Files:**
- Resolve: the 16 files below
- Modify: `src/app/templates/admin/pt_panel.html`, `src/app/templates/admin/sms_panel.html`, `tests/test_login_page.py`
- Create: `tests/test_admin_panels.py`

**Interfaces:**
- Produces: endpoints `admin_views.tdw_Panel`, `admin_views.sms_Panel`, `pt_admin_views.pt_Panel`; `login.html` receives `status` (dict with the keys `TdW`, `SmS`, `PT`)

- [x] **Step 1:** Start the merge.

```bash
git fetch origin
git switch -c unify-modules origin/main
git merge --no-ff origin/sms-module
```

- [x] **Step 2:** Resolve the conflicts as follows.

| File | Decision |
|---|---|
| `src/app/__init__.py` | Keep both: register `pt`, `pt_admin_views` **and** `sms` |
| `src/app/models.py` | Keep both: PT and SmS models. Keep PT's `BlockedPresentation`, which matches the existing databases |
| `src/app/auth.py` | PT's version as the base (closed page, `flash` messages, `status` dict). Add `StudentSMS`, `sms_logincode_exists` and a real `sms` login in place of PT's `pass`. Take the `next` handling and the error message in `adminLogin` from SmS; without `next`, go to `/admin/pt/panel` |
| `src/app/admin_views.py` | Routes and function names from SmS (`/admin/tdw/...`, `tdw_Panel`), **contents of the TdW functions from PT** (`...Secure`, names only in RAM), all SmS routes. Drop both TdW `download_*` routes: PT's panel no longer uses them, and SmS's version hands out the uploaded workbook |
| `templates/login.html` | PT, SmS is already in its list |
| `templates/admin/tdw_panel.html` | PT, with the function names changed to `tdw_*` |
| `templates/admin/admin_login.html` | PT's fields (`required`) plus SmS's error box |
| `templates/base.html` | Either, only a space differs |
| `static/base.css`, `static/login.css`, `static/admin/admin_login.css` | PT; mostly comments and spaces. PT also has `max-width: 1200px`, so check the SmS pages in Step 7 |
| `pyproject.toml` | All packages: `flask`, `gunicorn`, `flask-sqlalchemy`, `flask-migrate`, `openpyxl`, `python-dotenv`, `python-docx`, `reportlab`, `tzdata` |
| `.gitignore`, `docs/index.md` | Keep both |
| `docs/installation.md` | SmS (no quotes or spaces in `.env`) |
| `README.md` | PT, it lists all three modules |

- [x] **Step 3:** Fix what git merges **without** reporting a conflict.
  - `__init__.py`: SmS changed the prefix of `admin_views` from `/admin` to `/`, and git takes that silently. With PT's routes, every TdW admin page would move to `/tdw/...`. SmS's full `/admin/tdw/...` routes and the prefix `/` belong together.
  - `pt_panel.html`: change `admin_views.tdwPanel` to `admin_views.tdw_Panel`, otherwise the PT panel crashes.
  - All three panels: link to the other two. In `sms_panel.html` the PT link is only commented out.
  - `__init__.py`: PT's public fallback `SECRET_KEY` wins silently. Anyone could use it to forge an admin login if the variable is missing on the server. Replace it with `raise RuntimeError("SECRET_KEY is not set")`.
  - Delete `static/tdw/tdw_admin_panel.css` if nothing uses it any more.

- [x] **Step 4:** Add tests. In `tests/test_login_page.py`, extend `for name in ("TdW", "PT")` with `"SmS"`. Create `tests/test_admin_panels.py`:

```python
PANELS = ("/admin/tdw/panel", "/admin/sms/panel", "/admin/pt/panel")

def test_every_panel_opens_and_links_to_the_others(self):
    for url in PANELS:
        with self.subTest(url):
            page = self.admin.get(url)
            self.assertEqual(page.status_code, 200)
            for other in PANELS:
                if other != url:
                    self.assertIn(f'href="{other}"', page.text)

def test_panels_need_an_admin(self):
    for url in PANELS:
        with self.subTest(url):
            self.assertTrue(self.visitor.get(url).location.startswith("/admin_login"))

def test_tdw_admin_is_not_served_under_the_student_address(self):
    self.assertEqual(self.admin.get("/tdw/panel").status_code, 404)

def test_login_code_opens_only_its_own_module(self):
    # one student per module, all modules active
    for event in ("tdw", "sms", "pt"):
        with self.subTest(event):
            good = self.log_in(event, CODES[event])
            self.assertEqual(good.location, f"/{event}")
            bad = self.log_in(event, "wrong")
            self.assertNotEqual(bad.location, f"/{event}")

def test_app_refuses_to_start_without_a_secret_key(self):
    with mock.patch.dict(os.environ, SECRET_KEY=""):
        self.assertRaises(RuntimeError, create_app)
```

- [x] **Step 5:** Run `git grep -nE '^(<<<<<<<|>>>>>>>)'`. Expected: no output.
- [x] **Step 6:** Run the tests. Expected: `OK` with **no skipped tests**. The skips exist only because each branch lacks a module, so zero skips proves that all three are there.
- [x] **Step 7:** Start the app and click through: log in to each module, save a choice, open each admin panel, switch each module on and off. Check the SmS choice page on a phone width too.
**Changed while merging**, so that every module behaves as on its own branch:

- `login.css` was shared by the login page and the SmS choice page. SmS now has its own copy, `static/sms/sms_selection.css`, and its panel keeps its solid header.
- SmS keeps its own message for a wrong login code. Choosing a closed module shows "Bitte wählen Sie ein aktives Modul" again.
- After the admin login you land on the SmS panel if SmS is open and PT is not, otherwise on the PT panel.
- An admin whose session ends while sending a form lands on a panel, not on an address that only accepts forms.
- The tests are in `tests/test_all_modules.py` instead of `tests/test_admin_panels.py`.

- [ ] **Step 8:** Commit the merge, push `unify-modules`, and open the PR → `main`.

**For the reviewer:** most of the PR is existing SmS code. The decisions are in the merge commit; `git show --remerge-diff <merge commit>` shows only what was resolved by hand.

### Task 3: Go live and clean up

- [ ] **Step 1:** Merge PR 2 with a merge commit.
- [ ] **Step 2:** Start the merged app on a **copy** of the server database. Expected: SmS and PT tables exist, and the number of rows in the old tables is unchanged. (`db.create_all()` adds missing tables and leaves existing ones alone.)
- [ ] **Step 3:** On the server: make a backup, check that `SECRET_KEY` is set in `.env`, switch to `main`, restart.
- [ ] **Step 4:** Delete `tdw-module`, `pt-module`, `sms-module`, `unify-modules` and `claude/elegant-ellis-e9f49d` with its worktree. Use `git branch -d`, which refuses if something is not merged.
- [ ] **Step 5:** On GitHub, protect `main`: changes only through a PR with one review. It is not protected today.

**From then on:** one short branch per change, started from `main`, merged within days. No more branches per module.
