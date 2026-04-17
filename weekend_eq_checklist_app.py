import csv
import json
import os
import shutil
import traceback
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_NAME = "WeekendEQChecklist"
SCHEMA_VERSION = 2
DATE_FMT = "%Y-%m-%d"
KOR_WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]
NOTE_FIELDS = [
    ("equipment", "장비 / 세팅"),
    ("tracks", "청취 트랙"),
    ("best_change", "가장 잘 들린 변화"),
    ("confusing_change", "가장 혼란스러운 변화"),
    ("issue", "문제 지점"),
    ("next_review", "다음 점검 포인트"),
    ("memo", "자유 메모"),
]
DEFAULT_TEMPLATES = {
    "Weekend EQ": {
        "Saturday": [
            "이어팁/착용 위치 맞추기",
            "저역 밸런스 확인",
            "보컬 중심 위치 확인",
            "고역 피크/자극 점검",
            "좌우 밸런스 재확인",
        ],
        "Sunday": [
            "전날 이슈 재점검",
            "트랙별 변화 기록",
            "EQ 미세 조정",
            "장시간 청취 피로도 점검",
            "다음 주 개선안 정리",
        ],
        "Generic": ["EQ 관련 자유 점검 항목"],
    },
    "General Routine": {
        "Saturday": ["주간 루틴 검토", "환경 정리", "다음 주 목표 설정"],
        "Sunday": ["이번 주 회고", "내일 준비", "휴식/리셋 체크"],
        "Generic": ["일반 루틴 항목"],
    },
}
DEFAULT_PROFILES = ["General", "AZEL Gen2", "EA1000", "Speaker"]


@dataclass
class StoragePaths:
    app_dir: Path
    data_file: Path
    settings_file: Path
    backup_dir: Path
    exports_dir: Path


def get_storage_paths() -> StoragePaths:
    local = os.getenv("LOCALAPPDATA")
    if local:
        base = Path(local) / APP_NAME
    else:
        base = Path.home() / f".{APP_NAME}"
    backup = base / "backups"
    exports = base / "exports"
    for p in [base, backup, exports]:
        p.mkdir(parents=True, exist_ok=True)
    return StoragePaths(
        app_dir=base,
        data_file=base / "records.json",
        settings_file=base / "settings.json",
        backup_dir=backup,
        exports_dir=exports,
    )


def weekday_type(d: date) -> str:
    if d.weekday() == 5:
        return "Saturday"
    if d.weekday() == 6:
        return "Sunday"
    return "Generic"


def korean_date_label(d: date) -> str:
    return f"{d.year}년 {d.month}월 {d.day}일 ({KOR_WEEKDAYS[d.weekday()]})"


def safe_json_load(path: Path):
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


class DataStore:
    def __init__(self):
        self.paths = get_storage_paths()
        self.data = self._load_data_with_recovery()
        self.settings = self._load_settings()

    def _load_data_with_recovery(self):
        data = safe_json_load(self.paths.data_file)
        if data is None:
            legacy = self._load_legacy_data()
            return legacy if legacy else self._default_data()
        try:
            return self._normalize_data(data)
        except Exception:
            self._backup_corrupt_file(self.paths.data_file)
            return self._default_data()

    def _load_legacy_data(self):
        candidates = [Path("weekend_eq_records.json"), Path("records.json"), Path("data.json")]
        for c in candidates:
            if c.exists():
                raw = safe_json_load(c)
                if isinstance(raw, dict):
                    migrated = self._migrate_legacy(raw)
                    self.save_data(migrated)
                    return migrated
        return None

    def _backup_corrupt_file(self, file_path: Path):
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = self.paths.backup_dir / f"corrupt_{file_path.name}_{stamp}.bak"
        try:
            shutil.copy2(file_path, dest)
        except Exception:
            pass

    def _default_data(self):
        return {
            "schema_version": SCHEMA_VERSION,
            "profiles": DEFAULT_PROFILES.copy(),
            "templates": DEFAULT_TEMPLATES.copy(),
            "records": {},
        }

    def _migrate_legacy(self, raw):
        data = self._default_data()
        if "records" in raw and isinstance(raw["records"], dict):
            data["records"] = raw["records"]
        else:
            for key, value in raw.items():
                if isinstance(value, dict) and self._valid_date_key(key):
                    data["records"][key] = value
        return self._normalize_data(data)

    def _load_settings(self):
        s = safe_json_load(self.paths.settings_file)
        if not isinstance(s, dict):
            s = {}
        s.setdefault("window_geometry", "1200x780")
        s.setdefault("last_filters", {})
        s.setdefault("last_profile", "General")
        return s

    def _valid_date_key(self, key: str):
        try:
            datetime.strptime(key, DATE_FMT)
            return True
        except Exception:
            return False

    def _normalize_data(self, data):
        data.setdefault("schema_version", SCHEMA_VERSION)
        data.setdefault("profiles", DEFAULT_PROFILES.copy())
        data.setdefault("templates", DEFAULT_TEMPLATES.copy())
        data.setdefault("records", {})
        profiles = [p for p in data["profiles"] if isinstance(p, str) and p.strip()]
        if "General" not in profiles:
            profiles.insert(0, "General")
        data["profiles"] = profiles

        cleaned_records = {}
        for k, rec in data["records"].items():
            if not self._valid_date_key(k):
                continue
            cleaned_records[k] = self._normalize_record(k, rec)
        data["records"] = cleaned_records

        for mode, bundles in DEFAULT_TEMPLATES.items():
            data["templates"].setdefault(mode, {})
            for day_type, items in bundles.items():
                data["templates"][mode].setdefault(day_type, items.copy())
        data["schema_version"] = SCHEMA_VERSION
        return data

    def _normalize_record(self, date_key, rec):
        rec = rec if isinstance(rec, dict) else {}
        d = datetime.strptime(date_key, DATE_FMT).date()
        mode = rec.get("mode") if isinstance(rec.get("mode"), str) else "Weekend EQ"
        profile = rec.get("profile") if rec.get("profile") in self.data.get("profiles", DEFAULT_PROFILES) else "General"
        day_type = rec.get("day_type") if rec.get("day_type") in ["Saturday", "Sunday", "Generic"] else weekday_type(d)
        template_items = rec.get("template_items") if isinstance(rec.get("template_items"), list) else None
        if not template_items:
            template_items = self.get_template_items(mode, day_type)
        checks = rec.get("checks", {}) if isinstance(rec.get("checks"), dict) else {}
        check_map = {item: bool(checks.get(item, False)) for item in template_items}

        notes = rec.get("notes", {}) if isinstance(rec.get("notes"), dict) else {}
        structured = {field: str(notes.get(field, "")) for field, _ in NOTE_FIELDS}
        template_name = rec.get("template_name") if isinstance(rec.get("template_name"), str) else day_type

        return {
            "mode": mode,
            "profile": profile,
            "day_type": day_type,
            "template_name": template_name,
            "template_items": template_items,
            "checks": check_map,
            "notes": structured,
            "created_at": rec.get("created_at") or datetime.now().isoformat(timespec="seconds"),
            "updated_at": rec.get("updated_at") or datetime.now().isoformat(timespec="seconds"),
        }

    def get_template_items(self, mode: str, day_type: str):
        return list(self.data.get("templates", {}).get(mode, {}).get(day_type, DEFAULT_TEMPLATES["Weekend EQ"]["Generic"]))

    def ensure_record(self, date_key: str, mode: str = None, profile: str = None):
        if date_key in self.data["records"]:
            return self.data["records"][date_key]
        d = datetime.strptime(date_key, DATE_FMT).date()
        day_type = weekday_type(d)
        if mode is None:
            mode = "Weekend EQ"
        if profile is None or profile not in self.data["profiles"]:
            profile = "General"
        template_items = self.get_template_items(mode, day_type)
        rec = {
            "mode": mode,
            "profile": profile,
            "day_type": day_type,
            "template_name": day_type,
            "template_items": template_items,
            "checks": {item: False for item in template_items},
            "notes": {k: "" for k, _ in NOTE_FIELDS},
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        self.data["records"][date_key] = rec
        self.save_data()
        return rec

    def save_data(self, override=None):
        if override is not None:
            self.data = override
        tmp = self.paths.data_file.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        tmp.replace(self.paths.data_file)

    def save_settings(self):
        tmp = self.paths.settings_file.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self.settings, f, ensure_ascii=False, indent=2)
        tmp.replace(self.paths.settings_file)


class RoutineApp(ttk.Frame):
    def __init__(self, root):
        super().__init__(root, padding=10)
        self.root = root
        self.store = DataStore()
        self.note_save_job = None
        self.current_date = date.today()
        self.current_key = self.current_date.strftime(DATE_FMT)
        self.current_record = self.store.ensure_record(self.current_key, profile=self.store.settings.get("last_profile", "General"))
        self.check_vars = {}
        self.note_widgets = {}
        self.history_rows = []

        self.root.title("Weekend EQ / Routine Checklist")
        self.root.geometry(self.store.settings.get("window_geometry", "1200x780"))
        self.root.minsize(1000, 680)
        self.pack(fill="both", expand=True)

        self._build_style()
        self._build_ui()
        self.load_record(self.current_key)
        self.refresh_history()
        self.update_header()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_style(self):
        style = ttk.Style()
        style.configure("Section.TLabelframe", padding=8)
        style.configure("Title.TLabel", font=("Segoe UI", 13, "bold"))

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 8))

        self.date_label = ttk.Label(top, style="Title.TLabel")
        self.date_label.pack(side="left", padx=(0, 12))

        date_nav = ttk.Frame(top)
        date_nav.pack(side="left")
        self.year_var = tk.IntVar(value=self.current_date.year)
        self.month_var = tk.IntVar(value=self.current_date.month)
        self.day_var = tk.IntVar(value=self.current_date.day)
        ttk.Spinbox(date_nav, from_=2020, to=2100, width=6, textvariable=self.year_var).pack(side="left")
        ttk.Label(date_nav, text="년").pack(side="left", padx=(2, 6))
        ttk.Spinbox(date_nav, from_=1, to=12, width=4, textvariable=self.month_var).pack(side="left")
        ttk.Label(date_nav, text="월").pack(side="left", padx=(2, 6))
        ttk.Spinbox(date_nav, from_=1, to=31, width=4, textvariable=self.day_var).pack(side="left")
        ttk.Label(date_nav, text="일").pack(side="left", padx=(2, 8))
        ttk.Button(date_nav, text="날짜 열기", command=self.on_open_date).pack(side="left", padx=2)
        ttk.Button(date_nav, text="오늘", command=self.go_today).pack(side="left", padx=2)

        actions = ttk.Frame(top)
        actions.pack(side="right")
        ttk.Button(actions, text="통계", command=self.show_stats).pack(side="left", padx=3)
        ttk.Button(actions, text="템플릿 관리", command=self.open_template_manager).pack(side="left", padx=3)
        ttk.Button(actions, text="프로필 관리", command=self.open_profile_manager).pack(side="left", padx=3)
        ttk.Button(actions, text="내보내기/복원", command=self.open_export_dialog).pack(side="left", padx=3)

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True)

        left = ttk.Frame(body, padding=(0, 0, 10, 0))
        right = ttk.Frame(body)
        body.add(left, weight=4)
        body.add(right, weight=6)

        self._build_history(left)
        self._build_editor(right)

    def _build_history(self, parent):
        filter_box = ttk.LabelFrame(parent, text="기록 검색/필터", style="Section.TLabelframe")
        filter_box.pack(fill="x", pady=(0, 8))

        self.search_var = tk.StringVar(value=self.store.settings.get("last_filters", {}).get("search", ""))
        self.year_filter_var = tk.StringVar(value=self.store.settings.get("last_filters", {}).get("year", "전체"))
        self.month_filter_var = tk.StringVar(value=self.store.settings.get("last_filters", {}).get("month", "전체"))
        self.day_filter_var = tk.StringVar(value=self.store.settings.get("last_filters", {}).get("day", "전체"))
        self.profile_filter_var = tk.StringVar(value=self.store.settings.get("last_filters", {}).get("profile", "전체"))
        self.completed_only_var = tk.BooleanVar(value=self.store.settings.get("last_filters", {}).get("completed_only", False))
        self.notes_only_var = tk.BooleanVar(value=self.store.settings.get("last_filters", {}).get("notes_only", False))

        row1 = ttk.Frame(filter_box)
        row1.pack(fill="x", pady=2)
        ttk.Label(row1, text="검색").pack(side="left")
        s = ttk.Entry(row1, textvariable=self.search_var, width=28)
        s.pack(side="left", padx=6)
        s.bind("<KeyRelease>", lambda _e: self.refresh_history())

        row2 = ttk.Frame(filter_box)
        row2.pack(fill="x", pady=2)
        ttk.Label(row2, text="연/월").pack(side="left")
        year_vals = ["전체"] + [str(y) for y in range(date.today().year - 5, date.today().year + 2)]
        ttk.Combobox(row2, textvariable=self.year_filter_var, values=year_vals, width=7, state="readonly").pack(side="left", padx=4)
        month_vals = ["전체"] + [str(i) for i in range(1, 13)]
        ttk.Combobox(row2, textvariable=self.month_filter_var, values=month_vals, width=5, state="readonly").pack(side="left", padx=4)
        ttk.Combobox(row2, textvariable=self.day_filter_var, values=["전체", "Saturday", "Sunday", "Generic"], width=10, state="readonly").pack(side="left", padx=4)

        row3 = ttk.Frame(filter_box)
        row3.pack(fill="x", pady=2)
        ttk.Label(row3, text="프로필").pack(side="left")
        self.profile_filter_combo = ttk.Combobox(row3, textvariable=self.profile_filter_var, values=["전체"] + self.store.data["profiles"], width=14, state="readonly")
        self.profile_filter_combo.pack(side="left", padx=4)
        ttk.Checkbutton(row3, text="완료만", variable=self.completed_only_var, command=self.refresh_history).pack(side="left", padx=4)
        ttk.Checkbutton(row3, text="노트 있음", variable=self.notes_only_var, command=self.refresh_history).pack(side="left", padx=4)

        for var in [self.year_filter_var, self.month_filter_var, self.day_filter_var, self.profile_filter_var]:
            var.trace_add("write", lambda *_: self.refresh_history())

        table_box = ttk.LabelFrame(parent, text="기록 목록", style="Section.TLabelframe")
        table_box.pack(fill="both", expand=True)
        cols = ("date", "completion", "notes", "mode", "profile", "day")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", height=18)
        headings = {
            "date": "날짜",
            "completion": "완료율",
            "notes": "노트",
            "mode": "모드",
            "profile": "프로필",
            "day": "유형",
        }
        widths = {"date": 95, "completion": 60, "notes": 50, "mode": 100, "profile": 90, "day": 70}
        for c in cols:
            self.tree.heading(c, text=headings[c])
            self.tree.column(c, width=widths[c], anchor="center")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self.on_history_select)

        btm = ttk.Frame(parent)
        btm.pack(fill="x", pady=(6, 0))
        ttk.Button(btm, text="선택 기록 삭제", command=self.delete_selected_record).pack(side="right")

    def _build_editor(self, parent):
        context = ttk.LabelFrame(parent, text="현재 기록", style="Section.TLabelframe")
        context.pack(fill="x", pady=(0, 8))

        ttk.Label(context, text="모드").grid(row=0, column=0, sticky="w", padx=4, pady=2)
        self.mode_var = tk.StringVar()
        self.mode_combo = ttk.Combobox(context, textvariable=self.mode_var, values=list(self.store.data["templates"].keys()), width=18, state="readonly")
        self.mode_combo.grid(row=0, column=1, sticky="w", pady=2)
        self.mode_combo.bind("<<ComboboxSelected>>", self.on_mode_changed)

        ttk.Label(context, text="프로필").grid(row=0, column=2, sticky="w", padx=(20, 4), pady=2)
        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(context, textvariable=self.profile_var, values=self.store.data["profiles"], width=18, state="readonly")
        self.profile_combo.grid(row=0, column=3, sticky="w", pady=2)
        self.profile_combo.bind("<<ComboboxSelected>>", self.on_profile_changed)

        ttk.Label(context, text="템플릿").grid(row=1, column=0, sticky="w", padx=4, pady=2)
        self.template_var = tk.StringVar()
        self.template_combo = ttk.Combobox(context, textvariable=self.template_var, values=["Saturday", "Sunday", "Generic"], width=18, state="readonly")
        self.template_combo.grid(row=1, column=1, sticky="w", pady=2)
        self.template_combo.bind("<<ComboboxSelected>>", self.on_template_changed)

        ttk.Button(context, text="템플릿 내용 동기화", command=self.sync_template_items).grid(row=1, column=3, sticky="e", padx=4, pady=2)

        main = ttk.Panedwindow(parent, orient="vertical")
        main.pack(fill="both", expand=True)

        checklist_frame = ttk.LabelFrame(main, text="체크리스트", style="Section.TLabelframe")
        notes_frame = ttk.LabelFrame(main, text="구조화 노트", style="Section.TLabelframe")
        main.add(checklist_frame, weight=4)
        main.add(notes_frame, weight=6)

        self.checklist_inner = ttk.Frame(checklist_frame)
        self.checklist_inner.pack(fill="both", expand=True)

        notes_canvas = tk.Canvas(notes_frame, highlightthickness=0)
        notes_scroll = ttk.Scrollbar(notes_frame, orient="vertical", command=notes_canvas.yview)
        self.notes_inner = ttk.Frame(notes_canvas)
        self.notes_inner.bind(
            "<Configure>",
            lambda e: notes_canvas.configure(scrollregion=notes_canvas.bbox("all")),
        )
        notes_canvas.create_window((0, 0), window=self.notes_inner, anchor="nw")
        notes_canvas.configure(yscrollcommand=notes_scroll.set)
        notes_canvas.pack(side="left", fill="both", expand=True)
        notes_scroll.pack(side="right", fill="y")
        self._build_notes_fields()

    def _build_notes_fields(self):
        for idx, (key, label) in enumerate(NOTE_FIELDS):
            ttk.Label(self.notes_inner, text=label).grid(row=idx, column=0, sticky="nw", pady=4, padx=(0, 8))
            h = 4 if key == "memo" else 2
            text = tk.Text(self.notes_inner, height=h, width=56, wrap="word")
            text.grid(row=idx, column=1, sticky="ew", pady=4)
            text.bind("<KeyRelease>", self.on_note_changed)
            self.note_widgets[key] = text
        self.notes_inner.columnconfigure(1, weight=1)

    def update_header(self):
        self.date_label.config(text=korean_date_label(self.current_date))

    def on_open_date(self):
        try:
            d = date(self.year_var.get(), self.month_var.get(), self.day_var.get())
        except ValueError:
            messagebox.showerror("날짜 오류", "유효한 날짜를 선택해 주세요.")
            return
        self.load_record(d.strftime(DATE_FMT))

    def go_today(self):
        self.load_record(date.today().strftime(DATE_FMT))

    def load_record(self, date_key):
        self.current_key = date_key
        self.current_date = datetime.strptime(date_key, DATE_FMT).date()
        self.year_var.set(self.current_date.year)
        self.month_var.set(self.current_date.month)
        self.day_var.set(self.current_date.day)

        self.current_record = self.store.ensure_record(date_key, profile=self.store.settings.get("last_profile", "General"))
        self.mode_var.set(self.current_record["mode"])
        self.profile_var.set(self.current_record["profile"])
        self.template_var.set(self.current_record["day_type"])

        self.render_checklist()
        self.render_notes()
        self.update_header()
        self.refresh_history(select_key=date_key)

    def render_checklist(self):
        for w in self.checklist_inner.winfo_children():
            w.destroy()
        self.check_vars.clear()
        items = self.current_record.get("template_items", [])
        checks = self.current_record.get("checks", {})
        for i, item in enumerate(items):
            v = tk.BooleanVar(value=checks.get(item, False))
            cb = ttk.Checkbutton(self.checklist_inner, text=item, variable=v, command=self.on_check_changed)
            cb.grid(row=i, column=0, sticky="w", pady=3)
            self.check_vars[item] = v
        self.checklist_inner.columnconfigure(0, weight=1)

    def render_notes(self):
        notes = self.current_record.get("notes", {})
        for key, widget in self.note_widgets.items():
            widget.delete("1.0", "end")
            widget.insert("1.0", notes.get(key, ""))

    def on_check_changed(self):
        self.current_record["checks"] = {k: v.get() for k, v in self.check_vars.items()}
        self.touch_and_save()
        self.refresh_history(select_key=self.current_key)

    def on_note_changed(self, _event=None):
        if self.note_save_job:
            self.after_cancel(self.note_save_job)
        self.note_save_job = self.after(500, self.save_notes)

    def save_notes(self):
        self.note_save_job = None
        for key, widget in self.note_widgets.items():
            self.current_record["notes"][key] = widget.get("1.0", "end").strip()
        self.touch_and_save()
        self.refresh_history(select_key=self.current_key)

    def touch_and_save(self):
        self.current_record["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.store.data["records"][self.current_key] = self.current_record
        try:
            self.store.save_data()
        except Exception as e:
            messagebox.showerror("저장 오류", f"자동 저장 실패: {e}")

    def on_mode_changed(self, _event=None):
        mode = self.mode_var.get()
        if mode not in self.store.data["templates"]:
            return
        self.current_record["mode"] = mode
        self.sync_template_items(ask=False)

    def on_profile_changed(self, _event=None):
        p = self.profile_var.get()
        if p not in self.store.data["profiles"]:
            return
        self.current_record["profile"] = p
        self.store.settings["last_profile"] = p
        self.store.save_settings()
        self.touch_and_save()
        self.refresh_history(select_key=self.current_key)

    def on_template_changed(self, _event=None):
        t = self.template_var.get()
        if t not in ["Saturday", "Sunday", "Generic"]:
            return
        self.current_record["day_type"] = t
        self.current_record["template_name"] = t
        self.sync_template_items(ask=False)

    def sync_template_items(self, ask=True):
        if ask:
            if not messagebox.askyesno("템플릿 동기화", "현재 기록을 선택한 템플릿 구조로 덮어쓸까요?\n기존 체크 상태는 같은 항목명에 한해 유지됩니다."):
                return
        mode = self.current_record["mode"]
        day_type = self.current_record["day_type"]
        items = self.store.get_template_items(mode, day_type)
        old = self.current_record.get("checks", {})
        self.current_record["template_items"] = items
        self.current_record["checks"] = {item: old.get(item, False) for item in items}
        self.touch_and_save()
        self.render_checklist()
        self.refresh_history(select_key=self.current_key)

    def completion_rate(self, rec):
        items = rec.get("template_items", [])
        if not items:
            return 0
        done = sum(1 for i in items if rec.get("checks", {}).get(i, False))
        return int((done / len(items)) * 100)

    def has_notes(self, rec):
        notes = rec.get("notes", {})
        return any(str(v).strip() for v in notes.values())

    def refresh_history(self, select_key=None):
        existing = set(self.tree.get_children())
        for iid in existing:
            self.tree.delete(iid)
        records = self.store.data.get("records", {})
        keys = sorted(records.keys(), reverse=True)

        query = self.search_var.get().strip().lower()
        y = self.year_filter_var.get()
        m = self.month_filter_var.get()
        day = self.day_filter_var.get()
        pf = self.profile_filter_var.get()

        for k in keys:
            rec = records[k]
            d = datetime.strptime(k, DATE_FMT).date()
            if y != "전체" and d.year != int(y):
                continue
            if m != "전체" and d.month != int(m):
                continue
            if day != "전체" and rec.get("day_type") != day:
                continue
            if pf != "전체" and rec.get("profile") != pf:
                continue
            completion = self.completion_rate(rec)
            has_note = self.has_notes(rec)
            if self.completed_only_var.get() and completion < 100:
                continue
            if self.notes_only_var.get() and not has_note:
                continue
            searchable = f"{k} {rec.get('mode','')} {rec.get('profile','')} {' '.join(rec.get('template_items',[]))}"
            if query and query not in searchable.lower():
                continue

            self.tree.insert(
                "",
                "end",
                iid=k,
                values=(k, f"{completion}%", "Y" if has_note else "-", rec.get("mode", ""), rec.get("profile", ""), rec.get("day_type", "")),
            )

        self.store.settings["last_filters"] = {
            "search": self.search_var.get(),
            "year": self.year_filter_var.get(),
            "month": self.month_filter_var.get(),
            "day": self.day_filter_var.get(),
            "profile": self.profile_filter_var.get(),
            "completed_only": self.completed_only_var.get(),
            "notes_only": self.notes_only_var.get(),
        }
        self.store.save_settings()

        if select_key and select_key in self.tree.get_children():
            self.tree.selection_set(select_key)
            self.tree.see(select_key)

    def on_history_select(self, _event=None):
        selected = self.tree.selection()
        if not selected:
            return
        key = selected[0]
        if key != self.current_key:
            self.load_record(key)

    def delete_selected_record(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("안내", "삭제할 기록을 선택해 주세요.")
            return
        key = selected[0]
        if not messagebox.askyesno("기록 삭제", f"{key} 기록을 삭제할까요? 이 작업은 되돌릴 수 없습니다."):
            return
        self.store.data["records"].pop(key, None)
        self.store.save_data()
        fallback = date.today().strftime(DATE_FMT)
        self.load_record(fallback)

    def open_template_manager(self):
        win = tk.Toplevel(self)
        win.title("템플릿 관리")
        win.geometry("560x460")
        win.transient(self.root)

        mode_var = tk.StringVar(value=list(self.store.data["templates"].keys())[0])
        day_var = tk.StringVar(value="Saturday")
        listbox = tk.Listbox(win, height=15)

        def refresh_list():
            listbox.delete(0, "end")
            items = self.store.get_template_items(mode_var.get(), day_var.get())
            for i, item in enumerate(items, start=1):
                listbox.insert("end", f"{i}. {item}")

        top = ttk.Frame(win, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="모드").pack(side="left")
        ttk.Combobox(top, textvariable=mode_var, values=list(self.store.data["templates"].keys()), width=18, state="readonly").pack(side="left", padx=6)
        ttk.Label(top, text="유형").pack(side="left")
        ttk.Combobox(top, textvariable=day_var, values=["Saturday", "Sunday", "Generic"], width=12, state="readonly").pack(side="left", padx=6)
        mode_var.trace_add("write", lambda *_: refresh_list())
        day_var.trace_add("write", lambda *_: refresh_list())

        frame = ttk.Frame(win, padding=(10, 0, 10, 10))
        frame.pack(fill="both", expand=True)
        listbox.pack(in_=frame, side="left", fill="both", expand=True)
        btns = ttk.Frame(frame)
        btns.pack(side="right", fill="y", padx=(8, 0))

        def get_items():
            return self.store.data["templates"][mode_var.get()][day_var.get()]

        def save_and_refresh():
            self.store.save_data()
            refresh_list()
            if self.current_record["mode"] == mode_var.get() and self.current_record["day_type"] == day_var.get():
                self.profile_combo.configure(values=self.store.data["profiles"])

        def add_item():
            val = simple_prompt(win, "새 항목", "추가할 항목")
            if val:
                get_items().append(val)
                save_and_refresh()

        def edit_item():
            s = listbox.curselection()
            if not s:
                return
            idx = s[0]
            current = get_items()[idx]
            val = simple_prompt(win, "항목 수정", "항목명", current)
            if val:
                get_items()[idx] = val
                save_and_refresh()

        def delete_item():
            s = listbox.curselection()
            if not s:
                return
            idx = s[0]
            if messagebox.askyesno("템플릿 항목 삭제", "선택 항목을 삭제할까요?", parent=win):
                get_items().pop(idx)
                save_and_refresh()

        def move(delta):
            s = listbox.curselection()
            if not s:
                return
            idx = s[0]
            nidx = idx + delta
            items = get_items()
            if nidx < 0 or nidx >= len(items):
                return
            items[idx], items[nidx] = items[nidx], items[idx]
            save_and_refresh()
            listbox.selection_set(nidx)

        for txt, cmd in [
            ("추가", add_item),
            ("수정", edit_item),
            ("삭제", delete_item),
            ("위로", lambda: move(-1)),
            ("아래로", lambda: move(1)),
        ]:
            ttk.Button(btns, text=txt, command=cmd).pack(fill="x", pady=3)

        ttk.Label(win, text="* 기존 기록은 자동 변경되지 않습니다. 현재 기록에는 '템플릿 내용 동기화'를 사용하세요.").pack(anchor="w", padx=10, pady=(0, 8))
        refresh_list()

    def open_profile_manager(self):
        win = tk.Toplevel(self)
        win.title("프로필 관리")
        win.geometry("420x340")
        win.transient(self.root)

        listbox = tk.Listbox(win)
        listbox.pack(fill="both", expand=True, padx=10, pady=10)

        def refresh():
            listbox.delete(0, "end")
            for p in self.store.data["profiles"]:
                listbox.insert("end", p)
            self.profile_combo.configure(values=self.store.data["profiles"])
            self.profile_filter_combo.configure(values=["전체"] + self.store.data["profiles"])

        def add_profile():
            name = simple_prompt(win, "프로필 추가", "새 프로필 이름")
            if not name:
                return
            if name in self.store.data["profiles"]:
                messagebox.showinfo("안내", "이미 존재하는 프로필입니다.", parent=win)
                return
            self.store.data["profiles"].append(name)
            self.store.save_data()
            refresh()

        def rename_profile():
            s = listbox.curselection()
            if not s:
                return
            old = self.store.data["profiles"][s[0]]
            if old == "General":
                messagebox.showinfo("안내", "General 프로필은 이름을 변경할 수 없습니다.", parent=win)
                return
            new = simple_prompt(win, "프로필 이름 변경", "새 이름", old)
            if not new:
                return
            self.store.data["profiles"][s[0]] = new
            for rec in self.store.data["records"].values():
                if rec.get("profile") == old:
                    rec["profile"] = new
            self.store.save_data()
            refresh()

        def delete_profile():
            s = listbox.curselection()
            if not s:
                return
            target = self.store.data["profiles"][s[0]]
            if target == "General":
                messagebox.showinfo("안내", "General 프로필은 삭제할 수 없습니다.", parent=win)
                return
            if not messagebox.askyesno("프로필 삭제", f"{target} 프로필을 삭제하고 관련 기록은 General로 이동할까요?", parent=win):
                return
            self.store.data["profiles"].remove(target)
            for rec in self.store.data["records"].values():
                if rec.get("profile") == target:
                    rec["profile"] = "General"
            if self.current_record.get("profile") == target:
                self.current_record["profile"] = "General"
                self.profile_var.set("General")
            self.store.save_data()
            refresh()
            self.refresh_history(select_key=self.current_key)

        controls = ttk.Frame(win)
        controls.pack(fill="x", padx=10, pady=(0, 10))
        for txt, cmd in [("추가", add_profile), ("이름 변경", rename_profile), ("삭제", delete_profile)]:
            ttk.Button(controls, text=txt, command=cmd).pack(side="left", padx=4)
        refresh()

    def open_export_dialog(self):
        win = tk.Toplevel(self)
        win.title("내보내기 / 복원")
        win.geometry("460x300")
        win.transient(self.root)
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)

        def export_json():
            path = filedialog.asksaveasfilename(
                initialdir=str(self.store.paths.exports_dir),
                defaultextension=".json",
                filetypes=[("JSON", "*.json")],
                initialfile=f"weekend_eq_backup_{datetime.now().strftime('%Y%m%d_%H%M')}.json",
            )
            if not path:
                return
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.store.data, f, ensure_ascii=False, indent=2)
            messagebox.showinfo("완료", f"JSON 백업 저장: {path}", parent=win)

        def export_csv():
            path = filedialog.asksaveasfilename(
                initialdir=str(self.store.paths.exports_dir),
                defaultextension=".csv",
                filetypes=[("CSV", "*.csv")],
                initialfile=f"weekend_eq_records_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            )
            if not path:
                return
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(["date", "mode", "profile", "day_type", "completion", "has_notes", "updated_at"])
                for k, rec in sorted(self.store.data["records"].items()):
                    w.writerow([k, rec.get("mode"), rec.get("profile"), rec.get("day_type"), self.completion_rate(rec), self.has_notes(rec), rec.get("updated_at", "")])
            messagebox.showinfo("완료", f"CSV 저장: {path}", parent=win)

        def export_selected_md():
            path = filedialog.asksaveasfilename(
                initialdir=str(self.store.paths.exports_dir),
                defaultextension=".md",
                filetypes=[("Markdown", "*.md"), ("Text", "*.txt")],
                initialfile=f"record_{self.current_key}.md",
            )
            if not path:
                return
            rec = self.current_record
            lines = [f"# 기록 요약 - {self.current_key}", "", f"- 모드: {rec.get('mode')}", f"- 프로필: {rec.get('profile')}", f"- 유형: {rec.get('day_type')}", f"- 완료율: {self.completion_rate(rec)}%", "", "## 체크리스트"]
            for item in rec.get("template_items", []):
                lines.append(f"- [{'x' if rec.get('checks', {}).get(item, False) else ' '}] {item}")
            lines.append("\n## 노트")
            for key, label in NOTE_FIELDS:
                val = rec.get("notes", {}).get(key, "")
                lines.append(f"- **{label}**: {val}")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            messagebox.showinfo("완료", f"요약 저장: {path}", parent=win)

        def restore_json():
            path = filedialog.askopenfilename(
                initialdir=str(self.store.paths.exports_dir),
                filetypes=[("JSON", "*.json")],
            )
            if not path:
                return
            if not messagebox.askyesno("복원 확인", "현재 데이터가 백업된 뒤 선택 파일로 교체됩니다. 계속할까요?", parent=win):
                return
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            shutil.copy2(self.store.paths.data_file, self.store.paths.backup_dir / f"pre_restore_{stamp}.json") if self.store.paths.data_file.exists() else None
            raw = safe_json_load(Path(path))
            if raw is None:
                messagebox.showerror("복원 실패", "유효한 JSON 파일이 아닙니다.", parent=win)
                return
            self.store.data = self.store._normalize_data(raw)
            self.store.save_data()
            self.load_record(date.today().strftime(DATE_FMT))
            messagebox.showinfo("완료", "복원이 완료되었습니다.", parent=win)

        buttons = [
            ("전체 JSON 백업 내보내기", export_json),
            ("기록 CSV 내보내기", export_csv),
            ("현재 기록 Markdown/TXT 내보내기", export_selected_md),
            ("JSON 백업 복원", restore_json),
        ]
        for txt, cmd in buttons:
            ttk.Button(frame, text=txt, command=cmd).pack(fill="x", pady=4)
        ttk.Label(frame, text="* 기본 저장 위치: LocalAppData/WeekendEQChecklist/exports").pack(anchor="w", pady=(8, 0))

    def show_stats(self):
        records = self.store.data.get("records", {})
        today = date.today()
        month_prefix = today.strftime("%Y-%m")

        month_count = sum(1 for k in records if k.startswith(month_prefix))
        total = len(records)
        keys_sorted = sorted(records.keys())

        streak = 0
        longest = 0
        prev = None
        for k in keys_sorted:
            d = datetime.strptime(k, DATE_FMT).date()
            if prev and d == prev + timedelta(days=1):
                streak += 1
            else:
                streak = 1
            longest = max(longest, streak)
            prev = d

        sat_rates, sun_rates = [], []
        skipped = Counter()
        for rec in records.values():
            rate = self.completion_rate(rec)
            if rec.get("day_type") == "Saturday":
                sat_rates.append(rate)
            if rec.get("day_type") == "Sunday":
                sun_rates.append(rate)
            for item in rec.get("template_items", []):
                if not rec.get("checks", {}).get(item, False):
                    skipped[item] += 1

        sat_avg = round(sum(sat_rates) / len(sat_rates), 1) if sat_rates else 0
        sun_avg = round(sum(sun_rates) / len(sun_rates), 1) if sun_rates else 0
        top_skip = ", ".join([f"{i}({c})" for i, c in skipped.most_common(5)]) if skipped else "없음"

        text = (
            f"이번 달 세션 수: {month_count}\n"
            f"전체 세션 수: {total}\n"
            f"현재 연속 기록(날짜 기준): {streak}\n"
            f"최장 연속 기록: {longest}\n"
            f"토요일 평균 완료율: {sat_avg}%\n"
            f"일요일 평균 완료율: {sun_avg}%\n"
            f"가장 자주 미완료된 항목: {top_skip}"
        )
        messagebox.showinfo("통계 요약", text)

    def on_close(self):
        try:
            self.store.settings["window_geometry"] = self.root.winfo_geometry()
            self.store.save_settings()
            self.save_notes()
        except Exception:
            pass
        self.root.destroy()


def simple_prompt(parent, title, label, initial=""):
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent)
    win.grab_set()
    ttk.Label(win, text=label).pack(anchor="w", padx=10, pady=(10, 4))
    var = tk.StringVar(value=initial)
    ent = ttk.Entry(win, textvariable=var, width=42)
    ent.pack(padx=10, pady=(0, 10))
    ent.focus_set()
    out = {"value": None}

    def submit():
        val = var.get().strip()
        if val:
            out["value"] = val
        win.destroy()

    ttk.Button(win, text="확인", command=submit).pack(side="right", padx=10, pady=(0, 10))
    ttk.Button(win, text="취소", command=win.destroy).pack(side="right", pady=(0, 10))
    win.wait_window()
    return out["value"]


def main():
    root = tk.Tk()
    try:
        RoutineApp(root)
        root.mainloop()
    except Exception:
        traceback.print_exc()
        messagebox.showerror("오류", "예상치 못한 오류가 발생했습니다. 로그를 확인해 주세요.")


if __name__ == "__main__":
    main()
