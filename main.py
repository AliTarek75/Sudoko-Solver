import threading
import time
from collections import deque
import tkinter as tk
from tkinter import ttk

import algorithms
from algorithms import (
    select_unassigned_variable,
    order_domain_values,
    generate_grid,
)
from game import Game, ALL_CELLS, NEIGHBOURS, ARCS, make_domains, copy_domains

SPEED_LEVELS = [
    ("1", 2),
    ("2", 16),
    ("3", 128),
    ("4", 1024),
    ("5", 4096),
]


# ---------------------------------------------------------------- helpers
def cell_name(cell):
    return f"R{cell[0] + 1}C{cell[1] + 1}"


def describe(event):
    kind = event[0]
    if kind == "prune":
        return f"AC-3 removes {event[2]} from {cell_name(event[1])}"
    if kind == "assign":
        return f"Guess {event[2]} at {cell_name(event[1])}"
    if kind == "backtrack":
        return f"Backtrack: {event[2]} at {cell_name(event[1])} failed"
    if kind == "wipeout":
        return f"Dead end: {cell_name(event[1])} has no values left"
    return "AC-3 on the clues is done, search starts"


def find_conflicts(grid):
    """Return every cell that shares a row, column, or 3x3 box with an equal non-zero value."""
    bad = set()
    for cell in ALL_CELLS:
        value = grid[cell[0]][cell[1]]
        if value == 0:
            continue
        for other in NEIGHBOURS[cell]:
            if grid[other[0]][other[1]] == value:
                bad.add(cell)
                bad.add(other)
    return bad


def clamp(value, low, high):
    return max(low, min(high, value))


# ---------------------------------------------------------------- traceable solver
def trace_solve(grid):
    """Run AC-3 + backtracking while recording step-by-step steps for Replay."""
    trace = []
    domains, queue = make_domains(grid)

    for cell in ALL_CELLS:
        val = grid[cell[0]][cell[1]]
        if val != 0:
            for peer in NEIGHBOURS[cell]:
                if grid[peer[0]][peer[1]] == val:
                    trace.append(("wipeout", peer, val))
                    return None, trace

    def revise_traced(doms, xi, xj):
        removed = False
        if len(doms[xj]) == 1:
            one_value = next(iter(doms[xj]))
            if one_value in doms[xi]:
                doms[xi].remove(one_value)
                trace.append(("prune", xi, one_value))
                removed = True
        return removed

    def ac3_traced(doms, q):
        q = deque(q)
        while q:
            xi, xj = q.popleft()
            if revise_traced(doms, xi, xj):
                if len(doms[xi]) == 0:
                    trace.append(("wipeout", xi, None))
                    return False
                q.extend(ARCS[xi])
        return True

    if not ac3_traced(domains, queue):
        return None, trace

    trace.append(("ac3_done", None, None))

    def backtrack_traced(doms):
        cell = select_unassigned_variable(doms)
        if cell is None:
            return doms

        for value in order_domain_values(doms, cell):
            trace.append(("assign", cell, value))
            new_domains = copy_domains(doms)
            new_domains[cell] = {value}

            q = deque((xk, cell) for xk in NEIGHBOURS[cell])
            if ac3_traced(new_domains, q):
                result = backtrack_traced(new_domains)
                if result is not None:
                    return result

            trace.append(("backtrack", cell, value))

        return None

    result = backtrack_traced(domains)
    if result is None:
        return None, trace

    solved = [[next(iter(result[(r, c)])) for c in range(9)] for r in range(9)]
    return solved, trace


# ---------------------------------------------------------------- trace replay
class Replay:
    """Rebuilds domains step by step from recorded trace steps."""

    def __init__(self, grid, trace):
        self.grid = [row[:] for row in grid]
        self.trace = trace
        self.reset()

    def reset(self):
        self.domains, _ = make_domains(self.grid)
        self.stack = []
        self.pos = 0
        self.last = None
        self.counts = {"prune": 0, "assign": 0, "backtrack": 0}

    def forward(self):
        if self.pos >= len(self.trace):
            return False

        event = self.trace[self.pos]
        kind = event[0]

        if kind == "prune":
            cell, value = event[1], event[2]
            if cell in self.domains:
                self.domains[cell].discard(value)
                if self.stack:
                    self.stack[-1][2].append((cell, value))
        elif kind == "assign":
            cell, value = event[1], event[2]
            self.stack.append((cell, set(self.domains[cell]), []))
            self.domains[cell] = {value}
        elif kind == "wipeout":
            cell = event[1]
            if cell in self.domains:
                self.domains[cell] = set()
        elif kind == "backtrack":
            if self.stack:
                cell, old_domain, pruned = self.stack.pop()
                for pruned_cell, value in pruned:
                    self.domains[pruned_cell].add(value)
                self.domains[cell] = old_domain

        if kind in self.counts:
            self.counts[kind] += 1

        self.last = event
        self.pos += 1
        return True

    def seek(self, target):
        target = int(clamp(target, 0, len(self.trace)))
        if target < self.pos:
            self.reset()
        while self.pos < target:
            self.forward()

    def next_guess(self):
        while self.forward():
            if self.last is not None and self.last[0] in ("assign", "backtrack", "wipeout"):
                break


# ---------------------------------------------------------------- tkinter app
class SudokuTkApp(tk.Tk):
    BG = "#f3f5f9"
    PANEL_BG = "#ffffff"
    TEXT = "#212838"
    MUTED = "#70788a"
    LINE = "#bec5d2"
    THICK = "#283042"
    ACCENT = "#3465d6"
    GREEN = "#26925c"
    RED = "#ce3e3a"
    USER = "#1e80a0"
    TINT = "#eef2f9"
    PEER = "#e2ecfa"
    SELECTED = "#b4d0fa"
    BAD = "#ffb8b8"

    EVENT_BG = {
        "prune": "#ffee9c",
        "assign": "#baedc4",
        "backtrack": "#ffc8be",
        "wipeout": "#ff9696",
    }
    EVENT_FG = {
        "prune": "#9c6700",
        "assign": "#1e7849",
        "backtrack": "#b32b27",
        "wipeout": "#b32b27",
        "ac3_done": "#3465d6",
    }

    def __init__(self):
        super().__init__()
        self.title("Sudoku")
        self.geometry("1120x780")
        self.minsize(920, 660)
        self.resizable(True, True)
        self.configure(bg=self.BG)

        self.mode = "solver"
        self.selected = None
        self.bad = set()
        self.status_var = tk.StringVar(value="")

        # Solver state
        self.solver_grid = [[0] * 9 for _ in range(9)]
        self.replay = None
        self.playing = False
        self.accum = 0.0
        self.speed_level = 2
        self.show_domains = True
        self.run_info = None
        self._scrubbing = False
        self._timer_id = None
        self._last_highlighted_idx = None
        self._gen_token = 0

        # Enter mode state
        self.entry = [[0] * 9 for _ in range(9)]

        # Play mode state
        self.game = Game()
        self.play_grid = [[0] * 9 for _ in range(9)]
        self.play_started = False

        self._build_ui()
        self._bind_events()
        self.new_solver_puzzle()
        self._schedule_tick()

    # ------------------------------------------------------------ UI layout
    def _build_ui(self):
        self.columnconfigure(0, weight=1, minsize=460)
        self.columnconfigure(1, weight=1, minsize=420)
        self.rowconfigure(1, weight=1)

        top_bar = tk.Frame(self, bg=self.BG, padx=18, pady=10)
        top_bar.grid(row=0, column=0, columnspan=2, sticky="ew")

        self.tab_buttons = {}
        tabs = [
            ("solver", "1  AI Solver"),
            ("enter", "2  Enter Board"),
            ("play", "3  Interactive Play"),
        ]
        for idx, (mode_key, label) in enumerate(tabs):
            btn = tk.Button(
                top_bar,
                text=label,
                font=("Segoe UI", 11, "bold"),
                relief="flat",
                padx=14,
                pady=6,
                cursor="hand2",
                command=lambda m=mode_key: self.set_mode(m),
            )
            btn.grid(row=0, column=idx, padx=(0, 8))
            self.tab_buttons[mode_key] = btn

        left_frame = tk.Frame(self, bg=self.BG, padx=18, pady=4)
        left_frame.grid(row=1, column=0, sticky="nsew")
        left_frame.rowconfigure(0, weight=1)
        left_frame.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(left_frame, bg=self.BG, highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")

        self.status_label = tk.Label(
            left_frame,
            textvariable=self.status_var,
            font=("Segoe UI", 11, "bold"),
            fg=self.TEXT,
            bg=self.BG,
            anchor="w",
            justify="left",
            wraplength=520,
            pady=8,
        )
        self.status_label.grid(row=1, column=0, sticky="ew")

        right_frame = tk.Frame(
            self,
            bg=self.PANEL_BG,
            padx=16,
            pady=14,
            highlightbackground=self.LINE,
            highlightthickness=1,
        )
        right_frame.grid(row=1, column=1, padx=(0, 18), pady=(4, 18), sticky="nsew")
        right_frame.columnconfigure(0, weight=1)
        right_frame.rowconfigure(2, weight=1)

        self.panel_title = tk.Label(
            right_frame,
            text="AI Solver",
            font=("Segoe UI", 18, "bold"),
            fg=self.TEXT,
            bg=self.PANEL_BG,
            anchor="w",
        )
        self.panel_title.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self.controls_container = tk.Frame(right_frame, bg=self.PANEL_BG)
        self.controls_container.grid(row=1, column=0, sticky="ew")
        self.controls_container.columnconfigure(0, weight=1)

        self.detail_container = tk.Frame(right_frame, bg=self.PANEL_BG)
        self.detail_container.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        self.detail_container.columnconfigure(0, weight=1)
        self.detail_container.rowconfigure(0, weight=1)

        self._build_solver_panel()
        self._build_enter_panel()
        self._build_play_panel()
        self._refresh_tab_styles()
        self._show_mode_panel()

    def _build_solver_panel(self):
        self.solver_ctrl = tk.Frame(self.controls_container, bg=self.PANEL_BG)

        row1 = tk.Frame(self.solver_ctrl, bg=self.PANEL_BG)
        row1.pack(fill="x", pady=(0, 6))
        ttk.Button(row1, text="New puzzle", command=self.new_solver_puzzle).pack(side="left", padx=(0, 6))
        ttk.Button(row1, text="Solve with AI", command=self.run_solver).pack(side="left", padx=(0, 6))
        self.btn_domains = tk.Button(
            row1,
            text="Domains: ON",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.toggle_domains,
        )
        self.btn_domains.pack(side="left")

        row2 = tk.Frame(self.solver_ctrl, bg=self.PANEL_BG)
        row2.pack(fill="x", pady=(0, 8))
        self.btn_mrv = tk.Button(
            row2,
            text="MRV: ON",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.toggle_mrv,
        )
        self.btn_mrv.pack(side="left", padx=(0, 6))
        self.btn_lcv = tk.Button(
            row2,
            text="LCV: ON",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.toggle_lcv,
        )
        self.btn_lcv.pack(side="left")

        self.solver_info_lbl = tk.Label(
            self.solver_ctrl,
            text="",
            font=("Segoe UI", 10),
            fg=self.TEXT,
            bg=self.PANEL_BG,
            justify="left",
            anchor="w",
        )
        self.solver_info_lbl.pack(fill="x", pady=(2, 6))

        replay_row = tk.Frame(self.solver_ctrl, bg=self.PANEL_BG)
        replay_row.pack(fill="x", pady=(0, 6))
        self.replay_buttons = []
        replay_defs = [
            ("Reset", self.reset_replay),
            ("Back", self.back),
            ("Play", self.play_pause),
            ("Step", self.step),
            ("Guess", self.next_guess),
            ("End", self.to_end),
        ]
        for text, cmd in replay_defs:
            b = ttk.Button(replay_row, text=text, width=7, command=cmd)
            b.pack(side="left", padx=(0, 4))
            if text == "Play":
                self.btn_play_pause = b
            self.replay_buttons.append(b)

        self.scrub_var = tk.IntVar(value=0)
        self.scrub_scale = tk.Scale(
            self.solver_ctrl,
            from_=0,
            to=100,
            orient="horizontal",
            showvalue=False,
            variable=self.scrub_var,
            bg=self.PANEL_BG,
            highlightthickness=0,
            command=self._on_scrub,
        )
        self.scrub_scale.pack(fill="x")
        self.scrub_scale.bind("<ButtonPress-1>", lambda _e: setattr(self, "_scrubbing", True))
        self.scrub_scale.bind("<ButtonRelease-1>", self._on_scrub_release)

        self.pos_lbl = tk.Label(
            self.solver_ctrl,
            text="No trace recorded yet.",
            font=("Segoe UI", 9),
            fg=self.MUTED,
            bg=self.PANEL_BG,
            anchor="w",
        )
        self.pos_lbl.pack(fill="x")

        speed_row = tk.Frame(self.solver_ctrl, bg=self.PANEL_BG)
        speed_row.pack(fill="x", pady=(6, 4))
        tk.Label(speed_row, text="Speed:", font=("Segoe UI", 9, "bold"), fg=self.MUTED, bg=self.PANEL_BG).pack(
            side="left", padx=(0, 6)
        )
        self.speed_buttons = []
        for idx, (label, _rate) in enumerate(SPEED_LEVELS):
            btn = tk.Button(
                speed_row,
                text=label,
                font=("Segoe UI", 9, "bold"),
                relief="flat",
                padx=8,
                pady=2,
                cursor="hand2",
                command=lambda lvl=idx: self.set_speed_level(lvl),
            )
            btn.pack(side="left", padx=(0, 4))
            self.speed_buttons.append(btn)

        self.counts_lbl = tk.Label(
            self.solver_ctrl,
            text="",
            font=("Segoe UI", 10),
            fg=self.TEXT,
            bg=self.PANEL_BG,
            anchor="w",
        )
        self.counts_lbl.pack(fill="x", pady=(4, 0))

        self.solver_detail = tk.Frame(self.detail_container, bg=self.PANEL_BG)
        self.solver_detail.columnconfigure(0, weight=1)
        self.solver_detail.rowconfigure(1, weight=1)

        tk.Label(
            self.solver_detail,
            text="Trace Log",
            font=("Segoe UI", 10, "bold"),
            fg=self.TEXT,
            bg=self.PANEL_BG,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))

        log_frame = tk.Frame(self.solver_detail, bg=self.PANEL_BG)
        log_frame.grid(row=1, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.trace_listbox = tk.Listbox(
            log_frame,
            font=("Consolas", 9),
            bg="#f8f9fc",
            fg=self.TEXT,
            selectmode=tk.SINGLE,
            activestyle="none",
            relief="solid",
            bd=1,
        )
        scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.trace_listbox.yview)
        self.trace_listbox.configure(yscrollcommand=scrollbar.set)
        self.trace_listbox.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.trace_listbox.bind("<<ListboxSelect>>", self._on_trace_select)

    def _build_enter_panel(self):
        self.enter_ctrl = tk.Frame(self.controls_container, bg=self.PANEL_BG)
        r1 = tk.Frame(self.enter_ctrl, bg=self.PANEL_BG)
        r1.pack(fill="x", pady=(0, 6))
        ttk.Button(r1, text="Validate", command=self.check_entry).pack(side="left", padx=(0, 6))
        ttk.Button(r1, text="Solve with AI", command=self.solve_entry).pack(side="left", padx=(0, 6))
        ttk.Button(r1, text="Del cell", command=self.clear_selected_cell).pack(side="left")

        r2 = tk.Frame(self.enter_ctrl, bg=self.PANEL_BG)
        r2.pack(fill="x")
        ttk.Button(r2, text="Play this board", command=self.play_entry).pack(side="left", padx=(0, 6))
        ttk.Button(r2, text="Clear", command=self.clear_entry).pack(side="left")

        self.enter_detail = tk.Frame(self.detail_container, bg=self.PANEL_BG)
        tk.Label(
            self.enter_detail,
            text=(
                "Click a cell and type 1–9 (arrow keys move; 0, Backspace, Delete, or 'Del cell' clears).\n\n"
                "• Validate checks rows, columns, and 3×3 boxes for duplicates, then verifies solvability.\n"
                "• Solve with AI shows the final solution and records the full search trace.\n"
                "• Play this board loads your custom clues into Interactive Play mode."
            ),
            font=("Segoe UI", 10),
            fg=self.MUTED,
            bg=self.PANEL_BG,
            justify="left",
            anchor="nw",
            wraplength=380,
        ).pack(fill="both", expand=True)

    def _build_play_panel(self):
        self.play_ctrl = tk.Frame(self.controls_container, bg=self.PANEL_BG)
        r1 = tk.Frame(self.play_ctrl, bg=self.PANEL_BG)
        r1.pack(fill="x", pady=(0, 8))
        ttk.Button(r1, text="New puzzle", command=self.new_play_game).pack(side="left", padx=(0, 6))
        ttk.Button(r1, text="Del cell", command=self.clear_selected_cell).pack(side="left", padx=(0, 6))
        ttk.Button(r1, text="Restart", command=self.restart_play).pack(side="left", padx=(0, 6))
        ttk.Button(r1, text="Let AI solve", command=self.ai_from_play).pack(side="left")

        self.play_filled_lbl = tk.Label(
            self.play_ctrl,
            text="Filled: 0 / 81",
            font=("Segoe UI", 11, "bold"),
            fg=self.TEXT,
            bg=self.PANEL_BG,
            anchor="w",
        )
        self.play_filled_lbl.pack(fill="x")

        self.play_detail = tk.Frame(self.detail_container, bg=self.PANEL_BG)
        tk.Label(
            self.play_detail,
            text=(
                "Click an empty cell (or use arrow keys) and type 1–9 to place a digit.\n\n"
                "• Press 0, Backspace, Delete, or click 'Del cell' to clear a non-given cell.\n"
                "• Duplicate numbers in the same row, column, or 3×3 box are rejected and highlighted.\n"
                "• Given clues are locked in dark text; your entries appear in teal."
            ),
            font=("Segoe UI", 10),
            fg=self.MUTED,
            bg=self.PANEL_BG,
            justify="left",
            anchor="nw",
            wraplength=380,
        ).pack(fill="both", expand=True)

    # ------------------------------------------------------------ bindings & mode
    def _bind_events(self):
        self.canvas.bind("<Configure>", lambda _e: self.redraw())
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.bind("<KeyPress>", self._on_key_press)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_close(self):
        self._gen_token += 1
        self.playing = False
        if self._timer_id is not None:
            self.after_cancel(self._timer_id)
        self.destroy()

    def say(self, text, color=None):
        self.status_var.set(text)
        self.status_label.configure(fg=color or self.TEXT)

    def _refresh_tab_styles(self):
        for mode_key, btn in self.tab_buttons.items():
            if self.mode == mode_key:
                btn.configure(bg=self.ACCENT, fg="#ffffff")
            else:
                btn.configure(bg="#e2e8f4", fg=self.TEXT)

    def _show_mode_panel(self):
        for widget in (self.solver_ctrl, self.enter_ctrl, self.play_ctrl):
            widget.pack_forget()
        for widget in (self.solver_detail, self.enter_detail, self.play_detail):
            widget.grid_forget()

        if self.mode == "solver":
            self.panel_title.configure(text="AI Solver")
            self.solver_ctrl.pack(fill="x")
            self.solver_detail.grid(row=0, column=0, sticky="nsew")
            self._sync_solver_ui()
        elif self.mode == "enter":
            self.panel_title.configure(text="Enter Board")
            self.enter_ctrl.pack(fill="x")
            self.enter_detail.grid(row=0, column=0, sticky="nsew")
        else:
            self.panel_title.configure(text="Interactive Play")
            self.play_ctrl.pack(fill="x")
            self.play_detail.grid(row=0, column=0, sticky="nsew")
            self._sync_play_ui()

    def set_mode(self, mode):
        self.mode = mode
        self.playing = False
        self.selected = None
        self.bad = set()
        self.say("")
        if mode == "play" and not self.play_started:
            self.new_play_game()
        self._refresh_tab_styles()
        self._show_mode_panel()
        self.redraw()

    def _start_generation(self, on_ready):
        self._gen_token += 1
        token = self._gen_token
        self.say("Generating a puzzle...", self.MUTED)

        def worker():
            saved_mrv, saved_lcv = algorithms.MRV, algorithms.LCV
            try:
                algorithms.MRV = True
                algorithms.LCV = True
                game = generate_grid()
            finally:
                algorithms.MRV = saved_mrv
                algorithms.LCV = saved_lcv

            def finish(t=token, g=game):
                if t == self._gen_token:
                    on_ready(g)

            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------ mode 1: solver
    def new_solver_puzzle(self):
        self.playing = False
        self.replay = None
        self.run_info = None
        self._last_highlighted_idx = None
        self.trace_listbox.delete(0, tk.END)
        self._sync_solver_ui()
        self.redraw()

        def apply_puzzle(game):
            self.solver_grid = [row[:] for row in game.grid]
            self.say("")
            self._sync_solver_ui()
            self.redraw()

        self._start_generation(apply_puzzle)

    def run_solver(self):
        self._gen_token += 1
        grid = [row[:] for row in self.solver_grid]

        start = time.perf_counter()
        solution, trace = trace_solve(grid)
        ms = (time.perf_counter() - start) * 1000

        self._last_highlighted_idx = None
        self.replay = Replay(grid, trace)
        self.replay.seek(len(trace))
        self.playing = False
        self.run_info = {
            "solved": solution is not None,
            "ms": ms,
            "mrv": algorithms.MRV,
            "lcv": algorithms.LCV,
            "prune": sum(1 for e in trace if e[0] == "prune"),
            "assign": sum(1 for e in trace if e[0] == "assign"),
            "backtrack": sum(1 for e in trace if e[0] == "backtrack"),
        }

        self.trace_listbox.delete(0, tk.END)
        for idx, event in enumerate(trace, 1):
            self.trace_listbox.insert(tk.END, f"{idx:6d}  {describe(event)}")

        self._sync_solver_ui()
        self.say(f"Solved in {ms:.1f} ms. Showing final state; use Back/Reset/Scrub to trace.", self.GREEN)
        self.redraw()

    def toggle_domains(self):
        self.show_domains = not self.show_domains
        self._sync_solver_ui()
        self.redraw()

    def toggle_mrv(self):
        algorithms.MRV = not algorithms.MRV
        self._flags_changed()

    def toggle_lcv(self):
        algorithms.LCV = not algorithms.LCV
        self._flags_changed()

    def _flags_changed(self):
        self.replay = None
        self.playing = False
        self.run_info = None
        self._last_highlighted_idx = None
        self.trace_listbox.delete(0, tk.END)
        self._sync_solver_ui()
        self.say("Heuristics changed: press Solve with AI to run again.", self.MUTED)
        self.redraw()

    def set_speed_level(self, level):
        self.speed_level = int(clamp(level, 0, len(SPEED_LEVELS) - 1))
        self._sync_solver_ui()

    def speed(self):
        return SPEED_LEVELS[self.speed_level][1]

    def play_pause(self):
        if self.replay is None:
            return
        if self.playing:
            self.playing = False
            self._sync_solver_ui()
            return
        if self.replay.pos >= len(self.replay.trace):
            self.replay.reset()
        self.playing = True
        self._sync_solver_ui()

    def step(self):
        if self.replay is None:
            return
        self.playing = False
        self.replay.forward()
        self._sync_solver_ui()
        self.redraw()

    def back(self):
        if self.replay is None:
            return
        self.playing = False
        self.replay.seek(self.replay.pos - 1)
        self._sync_solver_ui()
        self.redraw()

    def next_guess(self):
        if self.replay is None:
            return
        self.playing = False
        self.replay.next_guess()
        self._sync_solver_ui()
        self.redraw()

    def to_end(self):
        if self.replay is None:
            return
        self.playing = False
        self.replay.seek(len(self.replay.trace))
        self._sync_solver_ui()
        self.redraw()

    def reset_replay(self):
        if self.replay is None:
            return
        self.playing = False
        self.replay.seek(0)
        self._sync_solver_ui()
        self.redraw()

    def _on_scrub(self, val):
        if self._scrubbing and self.replay is not None:
            self.playing = False
            self.replay.seek(int(float(val)))
            self._sync_solver_ui()
            self.redraw()

    def _on_scrub_release(self, _event):
        self._scrubbing = False
        if self.replay is not None:
            self.replay.seek(self.scrub_var.get())
            self._sync_solver_ui()
            self.redraw()

    def _on_trace_select(self, _event):
        if self.replay is None:
            return
        sel = self.trace_listbox.curselection()
        if sel:
            self.playing = False
            self.replay.seek(sel[0] + 1)
            self._sync_solver_ui()
            self.redraw()

    def _sync_solver_ui(self):
        if self.mode != "solver":
            return

        self.btn_domains.configure(
            text=f"Domains: {'ON' if self.show_domains else 'OFF'}",
            bg=self.ACCENT if self.show_domains else "#e2e8f4",
            fg="#ffffff" if self.show_domains else self.TEXT,
        )
        self.btn_mrv.configure(
            text=f"MRV: {'ON' if algorithms.MRV else 'OFF'}",
            bg=self.ACCENT if algorithms.MRV else "#e2e8f4",
            fg="#ffffff" if algorithms.MRV else self.TEXT,
        )
        self.btn_lcv.configure(
            text=f"LCV: {'ON' if algorithms.LCV else 'OFF'}",
            bg=self.ACCENT if algorithms.LCV else "#e2e8f4",
            fg="#ffffff" if algorithms.LCV else self.TEXT,
        )

        for idx, btn in enumerate(self.speed_buttons):
            active = idx == self.speed_level
            btn.configure(
                bg=self.ACCENT if active else "#e2e8f4",
                fg="#ffffff" if active else self.TEXT,
            )

        clues = 81 - sum(row.count(0) for row in self.solver_grid)
        info = self.run_info
        if info is None:
            info_text = f"Puzzle: {clues} clues\nPress Solve with AI to see the solution and trace."
        else:
            if not info["solved"]:
                result = "no solution"
            elif info["assign"] == 0:
                result = "solved by AC-3 alone, no guessing"
            else:
                result = f"AC-3 + search: {info['assign']} guesses, {info['backtrack']} backtracks"
            flags = f"MRV {'on' if info['mrv'] else 'off'}, LCV {'on' if info['lcv'] else 'off'}"
            info_text = f"Puzzle: {clues} clues\nResult: {result}\nTime: {info['ms']:.2f} ms ({flags})"
        self.solver_info_lbl.configure(text=info_text)

        has_replay = self.replay is not None
        for b in self.replay_buttons:
            b.configure(state="normal" if has_replay else "disabled")
        self.scrub_scale.configure(state="normal" if has_replay else "disabled")

        if not has_replay:
            self.btn_play_pause.configure(text="Play")
            self.pos_lbl.configure(text="Toggle Domains ON/OFF to inspect candidate sets on the board.")
            self.counts_lbl.configure(text="")
            return

        rp = self.replay
        total = len(rp.trace)
        self.btn_play_pause.configure(text="Pause" if self.playing else "Play")
        self.scrub_scale.configure(to=max(1, total))
        if not self._scrubbing:
            self.scrub_var.set(rp.pos)

        self.pos_lbl.configure(text=f"Step {rp.pos} / {total}")
        self.counts_lbl.configure(
            text=(
                f"Pruned: {rp.counts['prune']}   "
                f"Guesses: {rp.counts['assign']}   "
                f"Backtracks: {rp.counts['backtrack']}   "
                f"Depth: {len(rp.stack)}"
            )
        )

        self.trace_listbox.selection_clear(0, tk.END)
        prev_idx = self._last_highlighted_idx
        if prev_idx is not None and 0 <= prev_idx < self.trace_listbox.size():
            self.trace_listbox.itemconfig(prev_idx, bg="#f8f9fc", fg=self.MUTED)
            self._last_highlighted_idx = None

        if rp.pos > 0:
            cur_idx = rp.pos - 1
            kind = rp.trace[cur_idx][0]
            fg = self.EVENT_FG.get(kind, self.TEXT)
            self.trace_listbox.itemconfig(cur_idx, bg="#e4ecff", fg=fg)
            self.trace_listbox.see(cur_idx)
            self._last_highlighted_idx = cur_idx

    # ------------------------------------------------------------ mode 2: enter
    def check_entry(self):
        conflicts = find_conflicts(self.entry)
        self.bad = conflicts
        self.redraw()
        if conflicts:
            self.say("Invalid board: equal numbers share a row, column, or 3×3 box (red cells).", self.RED)
            return False

        if algorithms.solve(self.entry) is None:
            self.say("Valid clues, but this board has no solution.", self.RED)
            return False

        self.say("Valid board and a solution exists.", self.GREEN)
        return True

    def solve_entry(self):
        if self.check_entry():
            self.solver_grid = [row[:] for row in self.entry]
            self.mode = "solver"
            self.selected = None
            self._refresh_tab_styles()
            self._show_mode_panel()
            self.run_solver()

    def play_entry(self):
        if self.check_entry():
            self.load_play(self.entry)
            self.mode = "play"
            self.selected = None
            self._refresh_tab_styles()
            self._show_mode_panel()
            self.say("Board loaded. Click a cell and type 1–9.", self.MUTED)
            self.redraw()

    def clear_entry(self):
        self.entry = [[0] * 9 for _ in range(9)]
        self.bad = set()
        self.say("")
        self.redraw()

    # ------------------------------------------------------------ mode 3: play
    def new_play_game(self):
        def apply_game(game):
            self.game = game
            self.play_grid = [row[:] for row in game.grid]
            self.play_started = True
            self.bad = set()
            self._sync_play_ui()
            self.say("Click an empty cell and type 1–9.", self.MUTED)
            self.redraw()

        self._start_generation(apply_game)

    def load_play(self, grid):
        game = Game()
        for cell in ALL_CELLS:
            val = grid[cell[0]][cell[1]]
            if val != 0:
                game.place_number(cell, val)
                game.givens.add(cell)
        self.game = game
        self.play_grid = [row[:] for row in grid]
        self.play_started = True
        self.bad = set()
        self._sync_play_ui()

    def restart_play(self):
        self.load_play(self.play_grid)
        self.say("Board restarted.", self.MUTED)
        self.redraw()

    def ai_from_play(self):
        self.solver_grid = [row[:] for row in self.play_grid]
        self.mode = "solver"
        self.selected = None
        self._refresh_tab_styles()
        self._show_mode_panel()
        self.run_solver()

    def _sync_play_ui(self):
        if self.mode == "play":
            self.play_filled_lbl.configure(text=f"Filled: {self.game.filled} / 81")

    # ------------------------------------------------------------ typing & input
    def _board_geometry(self):
        w = max(1, self.canvas.winfo_width())
        h = max(1, self.canvas.winfo_height())
        size = max(270, min(w - 20, h - 20))
        cell = size / 9.0
        board_px = cell * 9.0
        ox = (w - board_px) / 2.0
        oy = (h - board_px) / 2.0
        return ox, oy, cell, board_px

    def _on_canvas_click(self, event):
        self.focus_set()
        if self.mode == "solver":
            return
        ox, oy, cell_px, board_px = self._board_geometry()
        if ox <= event.x < ox + board_px and oy <= event.y < oy + board_px:
            r = int(clamp((event.y - oy) // cell_px, 0, 8))
            c = int(clamp((event.x - ox) // cell_px, 0, 8))
            self.selected = (r, c)
            self.redraw()

    def clear_selected_cell(self):
        if self.selected is None:
            return
        r, c = cell = self.selected

        if self.mode == "enter":
            self.entry[r][c] = 0
            self.bad = set()
            self.say(f"Cleared {cell_name(cell)}.", self.MUTED)
            self.redraw()
            return

        if self.mode == "play":
            if cell in self.game.givens:
                self.say("That cell is a given clue and cannot be removed.", self.RED)
                return
            if self.game.remove_number(cell) is not None:
                self.bad = set()
                self._sync_play_ui()
                self.say(f"Cleared {cell_name(cell)}.", self.MUTED)
                self.redraw()

    def type_digit(self, value):
        if self.selected is None:
            return
        if value == 0:
            self.clear_selected_cell()
            return

        r, c = cell = self.selected

        if self.mode == "enter":
            self.entry[r][c] = value
            self.bad = set()
            self.say("")
            self.redraw()
            return

        if cell in self.game.givens:
            self.say("That cell is a given clue and cannot be changed.", self.RED)
            return
        if self.game.grid[r][c] == value:
            return

        duplicate = self.game.get_duplicate(cell, value)
        if duplicate:
            dup_cell = duplicate[0] if isinstance(duplicate, list) else duplicate
            dr, dc = dup_cell
            where = "row" if dr == r else "column" if dc == c else "3×3 box"
            self.bad = {cell, dup_cell}
            self.say(f"{value} is already in this {where} ({cell_name(dup_cell)}).", self.RED)
            self.redraw()
            return

        self.game.validate_human_input(cell, value)
        self.bad = set()
        self._sync_play_ui()
        if self.game.check_finished():
            self.say("Solved! Every row, column, and 3×3 box is valid.", self.GREEN)
        else:
            self.say(f"{value} placed at {cell_name(cell)}.", self.GREEN)
        self.redraw()

    def move_selection(self, dr, dc):
        if self.selected is None:
            self.selected = (0, 0)
        else:
            r, c = self.selected
            self.selected = (int(clamp(r + dr, 0, 8)), int(clamp(c + dc, 0, 8)))
        self.redraw()

    def _on_key_press(self, event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Listbox, tk.Scale)):
            return

        key = event.keysym
        if self.mode == "solver":
            if self.replay is None:
                return
            if key == "space":
                self.play_pause()
            elif key == "Right":
                self.step()
            elif key == "Left":
                self.back()
            return

        if key == "Up":
            self.move_selection(-1, 0)
        elif key == "Down":
            self.move_selection(1, 0)
        elif key == "Left":
            self.move_selection(0, -1)
        elif key == "Right":
            self.move_selection(0, 1)
        elif key in ("BackSpace", "Delete") or event.char == "0":
            self.clear_selected_cell()
        elif event.char in "123456789":
            self.type_digit(int(event.char))

    # ------------------------------------------------------------ animation tick
    def _schedule_tick(self):
        self._timer_id = self.after(16, self._on_tick)

    def _on_tick(self):
        dt = 0.016
        if self.playing and self.replay is not None:
            self.accum += dt * self.speed()
            steps = int(self.accum)
            self.accum -= steps
            for _ in range(steps):
                if not self.replay.forward():
                    break
            if self.replay.pos >= len(self.replay.trace):
                self.playing = False
            self._sync_solver_ui()
            self.redraw()
        self._schedule_tick()

    # ------------------------------------------------------------ canvas drawing
    def redraw(self):
        self.canvas.delete("all")
        ox, oy, cell_px, board_px = self._board_geometry()

        selected = self.selected if self.mode != "solver" else None
        last = None
        if (
            self.mode == "solver"
            and self.replay is not None
            and self.replay.last is not None
            and len(self.replay.last) > 1
            and self.replay.last[1] is not None
        ):
            last = self.replay.last

        digit_size = max(14, int(cell_px * 0.54))
        cand_size = max(8, int(cell_px * 0.21))
        f_digit = ("Segoe UI", digit_size, "bold")
        f_digit_light = ("Segoe UI", digit_size)
        f_cand = ("Segoe UI", cand_size, "bold")

        active_domains = None
        if self.mode == "solver" and self.show_domains:
            if self.replay is not None:
                active_domains = self.replay.domains
            else:
                active_domains, _ = make_domains(self.solver_grid)

        for r, c in ALL_CELLS:
            cell = (r, c)
            x0 = ox + c * cell_px
            y0 = oy + r * cell_px
            x1 = x0 + cell_px
            y1 = y0 + cell_px
            cx = (x0 + x1) / 2.0
            cy = (y0 + y1) / 2.0

            fill = self.TINT if (r // 3 + c // 3) % 2 == 1 else "#ffffff"
            if selected is not None:
                if cell == selected:
                    fill = self.SELECTED
                elif cell in NEIGHBOURS[selected]:
                    fill = self.PEER
            if last is not None and cell == last[1]:
                fill = self.EVENT_BG.get(last[0], fill)
            if cell in self.bad:
                fill = self.BAD

            self.canvas.create_rectangle(x0, y0, x1, y1, fill=fill, outline="")

            if self.mode == "solver":
                if self.replay is None:
                    val = self.solver_grid[r][c]
                    if val != 0:
                        self.canvas.create_text(cx, cy, text=str(val), font=f_digit, fill=self.TEXT)
                    elif active_domains is not None:
                        for d in active_domains.get(cell, set()):
                            dc, dr = (d - 1) % 3, (d - 1) // 3
                            px = x0 + (dc + 0.5) * cell_px / 3.0
                            py = y0 + (dr + 0.5) * cell_px / 3.0
                            self.canvas.create_text(px, py, text=str(d), font=f_cand, fill="#606a80")
                else:
                    domain = self.replay.domains.get(cell, set())
                    if len(domain) == 1:
                        given = self.solver_grid[r][c] != 0
                        val = next(iter(domain))
                        self.canvas.create_text(
                            cx,
                            cy,
                            text=str(val),
                            font=f_digit if given else f_digit_light,
                            fill=self.TEXT if given else self.ACCENT,
                        )
                    elif len(domain) == 0:
                        self.canvas.create_text(cx, cy, text="X", font=f_digit, fill=self.RED)
                    elif self.show_domains:
                        for d in domain:
                            dc, dr = (d - 1) % 3, (d - 1) // 3
                            px = x0 + (dc + 0.5) * cell_px / 3.0
                            py = y0 + (dr + 0.5) * cell_px / 3.0
                            self.canvas.create_text(px, py, text=str(d), font=f_cand, fill="#606a80")
            elif self.mode == "enter":
                val = self.entry[r][c]
                if val != 0:
                    self.canvas.create_text(cx, cy, text=str(val), font=f_digit, fill=self.TEXT)
            else:
                val = self.game.grid[r][c]
                if val != 0:
                    given = cell in self.game.givens
                    self.canvas.create_text(
                        cx,
                        cy,
                        text=str(val),
                        font=f_digit if given else f_digit_light,
                        fill=self.TEXT if given else self.USER,
                    )

        for i in range(10):
            width = 3 if i % 3 == 0 else 1
            color = self.THICK if i % 3 == 0 else self.LINE
            off = i * cell_px
            self.canvas.create_line(ox, oy + off, ox + board_px, oy + off, fill=color, width=width)
            self.canvas.create_line(ox + off, oy, ox + off, oy + board_px, fill=color, width=width)


if __name__ == "__main__":
    SudokuTkApp().mainloop()
    