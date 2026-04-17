# Weekend EQ / Routine Checklist App

A polished Tkinter desktop checklist/log app for regular personal use on Windows, while preserving the original weekend EQ workflow.

## Highlights

- Korean date header (`YYYY년 M월 D일 (요일)`).
- Date picker (year/month/day) for past/today/future records.
- Autosave by default:
  - Checkbox changes save immediately.
  - Structured note fields save with debounce (500ms).
- Data persistence in writable app-data folder:
  - `%LOCALAPPDATA%\WeekendEQChecklist\` on Windows
  - `~/.WeekendEQChecklist/` fallback on non-Windows
- History panel with filters:
  - search text
  - year/month
  - Saturday/Sunday/Generic
  - completed-only
  - notes-only
  - profile filter
- Mode/Template/Profile architecture:
  - Built-in modes: `Weekend EQ`, `General Routine`
  - User-editable templates by day type
  - Multiple user profiles with safe deletion/reassignment
- Export & restore:
  - Full JSON backup export
  - CSV export
  - Current record Markdown/TXT export
  - JSON backup restore (replace workflow)
- Stats summary dialog:
  - month total, overall total
  - current/longest streak
  - Saturday/Sunday average completion
  - most frequently skipped items

## Run

```bash
python weekend_eq_checklist_app.py
```

## Build single-file Windows EXE

### One-step (Windows)

```bat
build_exe.bat
```

### Manual pinned command

```bash
python -m pip install pyinstaller==6.16.0
pyinstaller --noconfirm --clean --onefile --windowed --name WeekendRoutineApp weekend_eq_checklist_app.py
```

Output:

- `dist/WeekendRoutineApp.exe`

## CI Build

GitHub Actions workflow: `.github/workflows/windows-build.yml`

- Builds one-file EXE on `windows-latest`
- Uploads artifact `WeekendRoutineApp-exe`

## Data and migration notes

- New schema stored in `records.json` under app-data folder.
- If legacy files (`weekend_eq_records.json`, `records.json`, `data.json`) exist in the current directory, app attempts safe migration.
- Corrupt JSON auto-recovery:
  - backup created in `backups/`
  - fallback to clean default schema

## UX notes

- Layout tuned using `ttk` + pane sections for practical daily use.
- Resizable window with persisted geometry.
- No manual save button by design (autosave-only workflow).

## Test report

See `TEST_REPORT.md`.
