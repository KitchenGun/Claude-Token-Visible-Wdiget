import tkinter as tk
from tkinter import ttk
import json
import glob
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

CLAUDE_DIR = Path.home() / ".claude" / "projects"

BG      = "#1C1C1E"
BG2     = "#2C2C2E"
BG3     = "#3A3A3C"
FG      = "#F2F2F7"
FG2     = "#8E8E93"
BAR_BG  = "#48484A"
BAR_FG  = "#5B9BD5"
DANGER  = "#FF453A"
WARNING = "#FFD60A"
BORDER  = "#48484A"
ACCENT  = "#1D9E75"

POLL_MS        = 60_000   # 1분 폴링 fallback
DEBOUNCE_MS    = 1_500    # 파일 변경 감지 후 1.5초 디바운스
SESSION_HOURS  = 5        # 세션 리셋 윈도우


# ── 데이터 수집 ───────────────────────────────────────────────────
def _parse_usage_from_file(fpath):
    session_id = Path(fpath).stem
    records = []
    try:
        with open(fpath, "r", encoding="utf-8") as fh:
            for line in fh:
                if "output_tokens" not in line:
                    continue
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                msg = d.get("message")
                if not isinstance(msg, dict):
                    continue
                usage = msg.get("usage")
                if not isinstance(usage, dict):
                    continue
                out_tok = usage.get("output_tokens", 0)
                if out_tok <= 0:
                    continue
                records.append({
                    "ts": d.get("timestamp", ""),
                    "in": usage.get("input_tokens", 0),
                    "out": out_tok,
                    "cache_read": usage.get("cache_read_input_tokens", 0),
                    "cache_create": usage.get("cache_creation_input_tokens", 0),
                })
    except (OSError, PermissionError):
        pass
    return session_id, records


def collect_all():
    session_map = {}
    all_records = []
    for fpath in glob.glob(str(CLAUDE_DIR / "*" / "*.jsonl")):
        sid, recs = _parse_usage_from_file(fpath)
        if recs:
            session_map[sid] = recs
            all_records.extend(recs)
    all_records.sort(key=lambda r: r["ts"])
    return session_map, all_records


def _sum_tokens(records):
    # cache_read는 한도 계산에 포함되지 않음 (Claude.ai 웹 기준)
    return sum(r["in"] + r["out"] + r["cache_create"] for r in records)


def get_session_window(all_records):
    """현재 세션 5시간 윈도우의 (시작 ISO, 종료 ISO, 남은시간) 반환.

    Claude의 세션은 첫 메시지 기준 5시간 롤링 윈도우.
    가장 최근 레코드에서 역으로 5시간 윈도우를 찾는다.
    """
    if not all_records:
        return None, None, None
    try:
        last_ts_str = all_records[-1]["ts"]
        last_dt = datetime.fromisoformat(last_ts_str.replace("Z", "+00:00"))
        window_start = last_dt - timedelta(hours=SESSION_HOURS)

        # 윈도우 시작보다 이후인 레코드 중 가장 오래된 것을 세션 시작으로
        session_start = last_dt
        for r in all_records:
            try:
                t = datetime.fromisoformat(r["ts"].replace("Z", "+00:00"))
                if t >= window_start:
                    session_start = t
                    break
            except Exception:
                continue

        reset_at = session_start + timedelta(hours=SESSION_HOURS)
        now = datetime.now(timezone.utc)
        remain = reset_at - now
        remain = remain if remain.total_seconds() > 0 else timedelta(0)

        session_start_iso = session_start.strftime("%Y-%m-%dT%H:%M:%S")
        return session_start_iso, reset_at.isoformat(), remain
    except Exception:
        return None, None, None


def _week_start_iso():
    now = datetime.now()
    days_since_mon = now.weekday()
    monday = (now - timedelta(days=days_since_mon)).replace(
        hour=11, minute=0, second=0, microsecond=0)
    if now < monday:
        monday -= timedelta(weeks=1)
    return monday.strftime("%Y-%m-%dT%H:%M:%S")


def _filter_since(records, since_iso):
    return [r for r in records if r["ts"] >= since_iso]


def _fmt_duration(td):
    total = int(td.total_seconds())
    if total <= 0:
        return "곧 재설정"
    h, m = total // 3600, (total % 3600) // 60
    return f"{h}시간 {m}분 후 재설정" if h else f"{m}분 후 재설정"


def _fmt_weekly_reset():
    now = datetime.now()
    days_until_mon = (7 - now.weekday()) % 7 or 7
    target = (now + timedelta(days=days_until_mon)).replace(
        hour=11, minute=0, second=0, microsecond=0)
    remain = target - now
    h = int(remain.total_seconds()) // 3600
    return f"(월) 오전 11:00에 재설정" if remain.days >= 1 else f"{h}시간 후 재설정"


# ── 파일 변경 감시 ────────────────────────────────────────────────
class _JonlWatcher(FileSystemEventHandler):
    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def on_modified(self, event):
        if not event.is_directory and event.src_path.endswith(".jsonl"):
            self._callback()

    def on_created(self, event):
        if not event.is_directory and event.src_path.endswith(".jsonl"):
            self._callback()


# ── 위젯 ─────────────────────────────────────────────────────────
class ClaudeWidget:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Claude 토큰 위젯")
        self.root.geometry("380x310+40+80")
        self.root.resizable(False, False)
        self.root.configure(bg=BG)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.96)
        self.root.overrideredirect(False)

        self.session_limit = tk.DoubleVar(value=1.25)
        self.weekly_limit  = tk.DoubleVar(value=3.27)
        self._drag_x = 0
        self._drag_y = 0
        self._debounce_id = None

        self._build_ui()
        self._start_watcher()
        self._refresh()

    # ── drag ──────────────────────────────────────────────────────
    def _start_drag(self, e):
        self._drag_x, self._drag_y = e.x, e.y

    def _do_drag(self, e):
        x = self.root.winfo_x() + (e.x - self._drag_x)
        y = self.root.winfo_y() + (e.y - self._drag_y)
        self.root.geometry(f"+{x}+{y}")

    # ── 파일 감시 시작 ─────────────────────────────────────────────
    def _start_watcher(self):
        handler = _JonlWatcher(self._on_file_change)
        self._observer = Observer()
        # projects 하위 디렉터리를 재귀 감시
        if CLAUDE_DIR.exists():
            self._observer.schedule(handler, str(CLAUDE_DIR), recursive=True)
        self._observer.daemon = True
        self._observer.start()

    def _on_file_change(self):
        """파일 변경 시 디바운스 후 갱신 (백그라운드 스레드에서 호출됨)."""
        self.root.after(0, self._debounce_refresh)

    def _debounce_refresh(self):
        """연속 변경을 하나로 묶어 DEBOUNCE_MS 후 한 번만 갱신."""
        if self._debounce_id:
            self.root.after_cancel(self._debounce_id)
        self._debounce_id = self.root.after(DEBOUNCE_MS, self._refresh)

    # ── UI ────────────────────────────────────────────────────────
    def _build_ui(self):
        r = self.root

        title_bar = tk.Frame(r, bg=BG2, height=36, cursor="fleur")
        title_bar.pack(fill="x")
        title_bar.bind("<ButtonPress-1>", self._start_drag)
        title_bar.bind("<B1-Motion>", self._do_drag)

        tk.Label(title_bar, text="플랜 사용량 한도", bg=BG2, fg=FG,
                 font=("Segoe UI", 11, "bold")).pack(side="left", padx=12, pady=8)

        tk.Label(title_bar, text="✕", bg=BG2, fg=FG2,
                 font=("Segoe UI", 11), cursor="hand2", padx=8
                 ).pack(side="right")
        r.winfo_children()[-1].bind("<Button-1>", lambda e: self._quit())

        tk.Label(title_bar, text="─", bg=BG2, fg=FG2,
                 font=("Segoe UI", 11), cursor="hand2", padx=8
                 ).pack(side="right")
        r.winfo_children()[-1].bind("<Button-1>", lambda e: r.iconify())

        self.plan_lbl = tk.Label(title_bar, text="Pro", bg=BG2, fg=FG2,
                                  font=("Segoe UI", 10))
        self.plan_lbl.pack(side="right", padx=(0, 6))

        body = tk.Frame(r, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        # ── 현재 세션 ──
        tk.Label(body, text="현재 세션", bg=BG, fg=FG,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.session_reset_lbl = tk.Label(body, text="", bg=BG, fg=FG2,
                                           font=("Segoe UI", 9))
        self.session_reset_lbl.pack(anchor="w", pady=(0, 5))

        sess_row = tk.Frame(body, bg=BG)
        sess_row.pack(fill="x")
        self.session_bar_bg = tk.Frame(sess_row, bg=BAR_BG, height=12)
        self.session_bar_bg.pack(side="left", fill="x", expand=True, pady=2)
        self.session_bar_bg.pack_propagate(False)
        self.session_bar = tk.Frame(self.session_bar_bg, bg=BAR_FG, height=12)
        self.session_bar.place(x=0, y=0, relheight=1, relwidth=0.001)
        self.session_pct_lbl = tk.Label(sess_row, text="0% 사용됨", bg=BG, fg=FG2,
                                         font=("Segoe UI", 9), width=11, anchor="e")
        self.session_pct_lbl.pack(side="right", padx=(10, 0))

        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(12, 12))

        # ── 주간 한도 ──
        tk.Label(body, text="주간 한도", bg=BG, fg=FG,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(body, text="모든 모델", bg=BG, fg=FG,
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 0))
        self.weekly_reset_lbl = tk.Label(body, text="", bg=BG, fg=FG2,
                                          font=("Segoe UI", 9))
        self.weekly_reset_lbl.pack(anchor="w", pady=(0, 5))

        week_row = tk.Frame(body, bg=BG)
        week_row.pack(fill="x")
        self.weekly_bar_bg = tk.Frame(week_row, bg=BAR_BG, height=12)
        self.weekly_bar_bg.pack(side="left", fill="x", expand=True, pady=2)
        self.weekly_bar_bg.pack_propagate(False)
        self.weekly_bar = tk.Frame(self.weekly_bar_bg, bg=BAR_FG, height=12)
        self.weekly_bar.place(x=0, y=0, relheight=1, relwidth=0.001)
        self.weekly_pct_lbl = tk.Label(week_row, text="0% 사용됨", bg=BG, fg=FG2,
                                        font=("Segoe UI", 9), width=11, anchor="e")
        self.weekly_pct_lbl.pack(side="right", padx=(10, 0))

        tk.Frame(body, bg=BORDER, height=1).pack(fill="x", pady=(12, 8))

        # ── 하단 ──
        bottom = tk.Frame(body, bg=BG)
        bottom.pack(fill="x")

        self.update_lbl = tk.Label(bottom, text="마지막 업데이트: --", bg=BG,
                                    fg=FG2, font=("Segoe UI", 8))
        self.update_lbl.pack(side="left")

        # 한도 설정 (우측)
        tk.Label(bottom, text="세션(M)", bg=BG, fg=FG2,
                 font=("Segoe UI", 8)).pack(side="left", padx=(16, 2))
        tk.Entry(bottom, textvariable=self.session_limit, bg=BG2, fg=FG,
                 insertbackground=FG, relief="flat", font=("Segoe UI", 8),
                 bd=2, width=4).pack(side="left")

        tk.Label(bottom, text="주간(M)", bg=BG, fg=FG2,
                 font=("Segoe UI", 8)).pack(side="left", padx=(8, 2))
        tk.Entry(bottom, textvariable=self.weekly_limit, bg=BG2, fg=FG,
                 insertbackground=FG, relief="flat", font=("Segoe UI", 8),
                 bd=2, width=4).pack(side="left")

        tk.Label(bottom, text="↻", bg=BG, fg=FG2,
                 font=("Segoe UI", 10), cursor="hand2").pack(side="right")
        bottom.winfo_children()[-1].bind("<Button-1>", lambda e: self._refresh())

    # ── 종료 ──────────────────────────────────────────────────────
    def _quit(self):
        self._observer.stop()
        self.root.destroy()

    # ── 게이지 ────────────────────────────────────────────────────
    @staticmethod
    def _update_bar(bar, pct_lbl, used, limit_raw):
        pct = min(used / limit_raw, 1.0) if limit_raw > 0 else 0
        color = DANGER if pct > 0.9 else (WARNING if pct > 0.7 else BAR_FG)
        bar.config(bg=color)
        bar.place(relwidth=max(pct, 0.003))
        pct_lbl.config(text=f"{round(pct * 100)}% 사용됨")

    # ── 갱신 ──────────────────────────────────────────────────────
    def _refresh(self):
        self._debounce_id = None

        session_map, all_records = collect_all()
        sess_limit = (self.session_limit.get() or 4.7) * 1e6
        week_limit = (self.weekly_limit.get() or 20.4) * 1e6

        # 현재 세션 (최근 5시간 윈도우)
        sess_start_iso, _, remain = get_session_window(all_records)
        if sess_start_iso:
            session_recs = _filter_since(all_records, sess_start_iso)
            session_used = _sum_tokens(session_recs)
        else:
            session_used = 0
            remain = None

        self.session_reset_lbl.config(
            text=_fmt_duration(remain) if remain and remain.total_seconds() > 0
            else "세션 정보 없음")
        self._update_bar(self.session_bar, self.session_pct_lbl,
                         session_used, sess_limit)

        # 주간
        week_start = _week_start_iso()
        weekly_used = _sum_tokens(_filter_since(all_records, week_start))
        self.weekly_reset_lbl.config(text=_fmt_weekly_reset())
        self._update_bar(self.weekly_bar, self.weekly_pct_lbl,
                         weekly_used, week_limit)

        now = datetime.now().strftime("%H:%M:%S")
        self.update_lbl.config(text=f"마지막 업데이트: {now}")

        # 1분 폴링 fallback (파일 감시가 실패할 경우 대비)
        self.root.after(POLL_MS, self._refresh)

    def run(self):
        self.root.mainloop()
        self._observer.join(timeout=2)


if __name__ == "__main__":
    ClaudeWidget().run()
