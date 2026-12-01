"""Sudoku Lab - tkinter front end.

All puzzle logic lives in game.py and algorithms.py:
  * Game              -> board state, duplicate checks, place / remove numbers
  * algorithms.solve  -> AC-3 + backtracking (pass trace=[] to record every step)
  * algorithms.generate_grid -> new puzzles
This file only draws things and replays the trace that algorithms.solve produced.
"""
import threading
import time
import tkinter as tk
from tkinter import ttk

import algorithms
from game import Game, ALL_CELLS, NEIGHBOURS, make_domains

FONT = "Segoe UI"

C = {
    "bg": "#eef1f6",
    "card": "#ffffff",
    "text": "#1f2937",
    "muted": "#6b7280",
    "line": "#c9d0dd",
    "thick": "#1f2937",
    "accent": "#2f5fd0",
    "green": "#1f8f5a",
    "red": "#d03b36",
    "user": "#0e7c9b",
    "tint": "#f1f4fa",
    "peer": "#e8effb",
    "same": "#cfe0fb",
    "selected": "#a9c8f8",
    "bad": "#ffc2c2",
    "log_bg": "#f7f9fc",
}

EVENT_BG = {"prune": "#fff0a8", "assign": "#bdeec8", "backtrack": "#ffcdc4", "wipeout": "#ff9d9d"}
EVENT_FG = {
    "prune": "#9c6700",
    "assign": "#1e7849",
    "backtrack": "#b32b27",
    "wipeout": "#b32b27",
    "ac3_done": "#2f5fd0",
}

SPEED_LEVELS = [("1", 2), ("2", 16), ("3", 128), ("4", 1024), ("5", 4096)]


# ---------------------------------------------------------------- small helpers
def clamp(value, low, high):
    return max(low, min(high, value))


def cell_name(cell):
    return f"R{cell[0] + 1}C{cell[1] + 1}"


def describe(event):
    kind, cell, value = event
    if kind == "prune":
        return f"AC-3 removes {value} from {cell_name(cell)}"
    if kind == "assign":
        return f"Guess {value} at {cell_name(cell)}"
    if kind == "backtrack":
        return f"Backtrack: {value} at {cell_name(cell)} failed"
    if kind == "wipeout":
        return f"Dead end: {cell_name(cell)} has no values left"
    return "AC-3 on the clues is done, search starts"


def game_from_grid(grid):
    """Build a Game whose non-zero cells are locked givens."""
    game = Game()
    for cell in ALL_CELLS:
        value = grid[cell[0]][cell[1]]
        if value:
            game.place_number(cell, value)
            game.givens.add(cell)
    return game


def givens_grid(game):
    """The puzzle as it was before the player typed anything."""
    return [[game.grid[r][c] if (r, c) in game.givens else 0 for c in range(9)] for r in range(9)]


def find_conflicts(grid):
    """Cells that clash, found with Game.get_duplicate (no second rule engine)."""
    game = Game()
    bad = set()
    for cell in ALL_CELLS:
        value = grid[cell[0]][cell[1]]
        if value:
            dup = game.get_duplicate(cell, value)
            if dup is None:
                game.place_number(cell, value)
            else:
                bad.update((cell, dup))
    return bad


# ---------------------------------------------------------------- trace replay
class Replay:
    """Rebuilds the domains step by step from the trace recorded by algorithms.solve."""

    def __init__(self, grid, trace):
        self.grid = [row[:] for row in grid]
        self.trace = trace
        self.reset()

    def reset(self):
        self.domains, _ = make_domains(self.grid)
        self.stack = []     # (cell, old_domain, pruned) for every guess currently active
        self.pos = 0
        self.last = None
        self.counts = {"prune": 0, "assign": 0, "backtrack": 0}

    def forward(self):
        if self.pos >= len(self.trace):
            return False

        event = self.trace[self.pos]
        kind, cell, value = event

        if kind == "prune":
            self.domains[cell].discard(value)
            if self.stack:
                self.stack[-1][2].append((cell, value))
        elif kind == "assign":
            self.stack.append((cell, set(self.domains[cell]), []))
            self.domains[cell] = {value}
        elif kind == "wipeout":
            self.domains[cell] = set()
        elif kind == "backtrack":
            if self.stack:
                guess_cell, old_domain, pruned = self.stack.pop()
                for pruned_cell, pruned_value in pruned:
                    self.domains[pruned_cell].add(pruned_value)
                self.domains[guess_cell] = old_domain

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
            if self.last[0] in ("assign", "backtrack", "wipeout"):
                break


# ---------------------------------------------------------------- flat button
class Btn(tk.Button):
    KINDS = {
        "primary": ("#2f5fd0", "#ffffff", "#2650b3"),
        "neutral": ("#e6ebf4", "#1f2937", "#d8dfec"),
        "ghost": ("#ffffff", "#1f2937", "#e6ebf4"),
    }

    def __init__(self, parent, text, command, kind="neutral", **kw):
        font = kw.pop("font", (FONT, 10, "bold"))
        padx = kw.pop("padx", 12)
        pady = kw.pop("pady", 6)
        super().__init__(
            parent, text=text, command=command, relief="flat", bd=0, padx=padx, pady=pady,
            font=font, cursor="hand2", disabledforeground="#a3acbd", takefocus=0, **kw,
        )
        self.set_kind(kind)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)

    def set_kind(self, kind):
        self.kind = kind
        bg, fg, hover = self.KINDS[kind]
        self._bg, self._hover = bg, hover
        self.configure(bg=bg, fg=fg, activebackground=hover, activeforeground=fg)

    def _enter(self, _e):
        if str(self["state"]) == "normal":
            self.configure(bg=self._hover)

    def _leave(self, _e):
        self.configure(bg=self._bg)


# ---------------------------------------------------------------- application
class SudokuApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sudoku Lab")
        self.geometry("1180x800")
        self.minsize(980, 700)
        self.configure(bg=C["bg"])

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Horizontal.TScale", background=C["card"], troughcolor="#dfe5f0")
        style.configure("Vertical.TScrollbar", background="#dfe5f0", troughcolor=C["card"], bordercolor=C["card"])

        self.mode = "solver"
        self.selected = None
        self.bad = set()
        self.busy = False
        self.closing = False
        self.status_var = tk.StringVar(value="")
        self._busy_buttons = []

        # solver mode
        self.solver_grid = [[0] * 9 for _ in range(9)]
        self.replay = None
        self.playing = False
        self.accum = 0.0
        self.speed_level = 2
        self.show_domains = True
        self.run_info = None
        self._scrubbing = False
        self._last_row = None

        # enter mode
        self.entry = [[0] * 9 for _ in range(9)]

        # play mode
        self.game = Game()
        self.play_ready = False
        self.play_done = False
        self.play_solution = None
        self.undo_stack = []
        self.t_start = None
        self.t_elapsed = 0.0

        self._build_ui()
        self._bind_events()
        self.new_solver_puzzle()
        self._tick()

    # ------------------------------------------------------------ layout
    def _build_ui(self):
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=0, minsize=450)
        self.rowconfigure(1, weight=1)

        header = tk.Frame(self, bg=C["bg"], padx=22, pady=14)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        tk.Label(header, text="Sudoku Lab", font=(FONT, 20, "bold"), fg=C["text"], bg=C["bg"]).pack(side="left")
        tk.Label(header, text="CSP solver: AC-3 + backtracking", font=(FONT, 10), fg=C["muted"], bg=C["bg"]).pack(
            side="left", padx=(12, 0), pady=(8, 0)
        )

        tabs = tk.Frame(header, bg=C["bg"])
        tabs.pack(side="right")
        self.tab_buttons = {}
        for key, label in (("solver", "AI Solver"), ("enter", "Enter Board"), ("play", "Play")):
            b = Btn(tabs, label, lambda k=key: self.set_mode(k), kind="ghost", padx=16, pady=7)
            b.pack(side="left", padx=(6, 0))
            self.tab_buttons[key] = b

        board_col = tk.Frame(self, bg=C["bg"], padx=22)
        board_col.grid(row=1, column=0, sticky="nsew")
        board_col.rowconfigure(0, weight=1)
        board_col.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(board_col, bg=C["bg"], highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")

        self.status_label = tk.Label(
            board_col, textvariable=self.status_var, font=(FONT, 11, "bold"), fg=C["text"],
            bg=C["bg"], anchor="w", justify="left", pady=10,
        )
        self.status_label.grid(row=1, column=0, sticky="ew")

        side = tk.Frame(self, bg=C["card"], highlightbackground=C["line"], highlightthickness=1, padx=18, pady=16)
        side.grid(row=1, column=1, sticky="nsew", padx=(0, 22), pady=(0, 22))
        self.panel_title = tk.Label(side, text="", font=(FONT, 17, "bold"), fg=C["text"], bg=C["card"], anchor="w")
        self.panel_title.pack(fill="x", pady=(0, 10))
        host = tk.Frame(side, bg=C["card"])
        host.pack(fill="both", expand=True)

        self.panels = {
            "solver": self._build_solver_panel(host),
            "enter": self._build_enter_panel(host),
            "play": self._build_play_panel(host),
        }
        self._refresh_tabs()
        self._show_panel()

    def _row(self, parent, pady=(0, 6)):
        row = tk.Frame(parent, bg=C["card"])
        row.pack(fill="x", pady=pady)
        return row

    def _busy_btn(self, parent, text, command, kind="neutral", **kw):
        b = Btn(parent, text, command, kind=kind, **kw)
        self._busy_buttons.append(b)
        return b

    def _make_pad(self, parent):
        pad = tk.Frame(parent, bg=C["card"])
        for i in range(5):
            pad.columnconfigure(i, weight=1, uniform="pad")
        for v in range(1, 10):
            Btn(pad, str(v), lambda d=v: self.type_digit(d), font=(FONT, 14, "bold"), pady=8, padx=0).grid(
                row=(v - 1) // 5, column=(v - 1) % 5, sticky="ew", padx=2, pady=2
            )
        Btn(pad, "Erase", lambda: self.type_digit(0), pady=8, padx=0).grid(row=1, column=4, sticky="ew", padx=2, pady=2)
        return pad

    def _build_solver_panel(self, host):
        p = tk.Frame(host, bg=C["card"])

        row = self._row(p)
        self._busy_btn(row, "New puzzle", self.new_solver_puzzle).pack(side="left", padx=(0, 6))
        self._busy_btn(row, "Solve with AI", self.run_solver, kind="primary").pack(side="left")

        row = self._row(p)
        self.btn_domains = Btn(row, "", self.toggle_domains)
        self.btn_domains.pack(side="left", padx=(0, 6))
        self.btn_mrv = self._busy_btn(row, "", self.toggle_mrv)
        self.btn_mrv.pack(side="left", padx=(0, 6))
        self.btn_lcv = self._busy_btn(row, "", self.toggle_lcv)
        self.btn_lcv.pack(side="left")

        self.solver_info_lbl = tk.Label(p, text="", font=(FONT, 10), fg=C["muted"], bg=C["card"], anchor="w", justify="left")
        self.solver_info_lbl.pack(fill="x", pady=(2, 6))

        stats = tk.Frame(p, bg=C["card"])
        stats.pack(fill="x", pady=(0, 8))
        self.stat_vars = {}
        for i, (key, label) in enumerate((("time", "Time"), ("guesses", "Guesses"), ("backtracks", "Backtracks"), ("prunes", "Prunes"))):
            stats.columnconfigure(i, weight=1, uniform="stat")
            tile = tk.Frame(stats, bg=C["tint"], padx=8, pady=6)
            tile.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
            var = tk.StringVar(value="-")
            self.stat_vars[key] = var
            tk.Label(tile, textvariable=var, font=(FONT, 13, "bold"), fg=C["text"], bg=C["tint"]).pack(anchor="w")
            tk.Label(tile, text=label, font=(FONT, 8), fg=C["muted"], bg=C["tint"]).pack(anchor="w")

        transport = tk.Frame(p, bg=C["card"])
        transport.pack(fill="x")
        self.replay_buttons = []
        for i, (text, cmd) in enumerate(
            [("Reset", self.reset_replay), ("Back", self.back), ("Play", self.play_pause),
             ("Step", self.step), ("Guess", self.next_guess), ("End", self.to_end)]
        ):
            transport.columnconfigure(i, weight=1, uniform="tr")
            b = Btn(transport, text, cmd, kind="primary" if text == "Play" else "neutral", padx=4)
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            if text == "Play":
                self.btn_play_pause = b
            self.replay_buttons.append(b)

        self.scrub_var = tk.DoubleVar(value=0)
        self.scrub_scale = ttk.Scale(p, from_=0, to=1, orient="horizontal", variable=self.scrub_var, command=self._on_scrub)
        self.scrub_scale.pack(fill="x", pady=(8, 0))
        self.scrub_scale.bind("<ButtonPress-1>", lambda _e: setattr(self, "_scrubbing", True))
        self.scrub_scale.bind("<ButtonRelease-1>", self._on_scrub_release)

        self.pos_lbl = tk.Label(p, text="", font=(FONT, 9), fg=C["muted"], bg=C["card"], anchor="w")
        self.pos_lbl.pack(fill="x")

        row = self._row(p, pady=(6, 2))
        tk.Label(row, text="Speed", font=(FONT, 9, "bold"), fg=C["muted"], bg=C["card"]).pack(side="left", padx=(0, 8))
        self.speed_buttons = []
        for idx, (label, _rate) in enumerate(SPEED_LEVELS):
            b = Btn(row, label, lambda lvl=idx: self.set_speed_level(lvl), padx=10, pady=2, font=(FONT, 9, "bold"))
            b.pack(side="left", padx=(0, 4))
            self.speed_buttons.append(b)

        self.counts_lbl = tk.Label(p, text="", font=(FONT, 9), fg=C["text"], bg=C["card"], anchor="w")
        self.counts_lbl.pack(fill="x", pady=(2, 4))

        legend = tk.Frame(p, bg=C["card"])
        legend.pack(fill="x", pady=(0, 6))
        for kind, name in (("prune", "AC-3 prune"), ("assign", "Guess"), ("backtrack", "Backtrack"), ("wipeout", "Dead end")):
            tk.Label(legend, text="   ", bg=EVENT_BG[kind]).pack(side="left")
            tk.Label(legend, text=name, font=(FONT, 8), fg=C["muted"], bg=C["card"]).pack(side="left", padx=(3, 10))

        log = tk.Frame(p, bg=C["card"])
        log.pack(fill="both", expand=True)
        log.rowconfigure(0, weight=1)
        log.columnconfigure(0, weight=1)
        self.trace_listbox = tk.Listbox(
            log, font=("Consolas", 9), bg=C["log_bg"], fg=C["text"], selectmode=tk.SINGLE,
            activestyle="none", relief="flat", highlightthickness=1, highlightbackground=C["line"],
            selectbackground="#dfe8fb", selectforeground=C["text"], exportselection=False,
        )
        sb = ttk.Scrollbar(log, orient="vertical", command=self.trace_listbox.yview)
        self.trace_listbox.configure(yscrollcommand=sb.set)
        self.trace_listbox.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.trace_listbox.bind("<<ListboxSelect>>", self._on_trace_select)
        return p

    def _build_enter_panel(self, host):
        p = tk.Frame(host, bg=C["card"])

        row = self._row(p)
        Btn(row, "Validate", self.check_entry).pack(side="left", padx=(0, 6))
        self._busy_btn(row, "Solve with AI", self.solve_entry, kind="primary").pack(side="left", padx=(0, 6))
        self._busy_btn(row, "Play this board", self.play_entry).pack(side="left")

        row = self._row(p)
        Btn(row, "Delete cell", self.clear_selected_cell).pack(side="left", padx=(0, 6))
        Btn(row, "Clear all", self.clear_entry).pack(side="left")

        tk.Label(p, text="Paste 81 characters (digits, 0 or . for empty)", font=(FONT, 9), fg=C["muted"], bg=C["card"], anchor="w").pack(fill="x", pady=(10, 2))
        row = self._row(p)
        self.paste_var = tk.StringVar()
        tk.Entry(row, textvariable=self.paste_var, font=("Consolas", 10), relief="flat", highlightthickness=1,
                 highlightbackground=C["line"], highlightcolor=C["accent"]).pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 6))
        Btn(row, "Load", self.load_string).pack(side="left")

        self._make_pad(p).pack(fill="x", pady=(12, 10))

        tk.Label(
            p,
            text=(
                "Click a cell, then type 1-9 or use the pad. Arrow keys move.\n\n"
                "Validate checks every row, column and box for duplicates, then "
                "asks the solver whether a solution exists."
            ),
            font=(FONT, 10), fg=C["muted"], bg=C["card"], justify="left", anchor="nw", wraplength=390,
        ).pack(fill="x")
        return p

    def _build_play_panel(self, host):
        p = tk.Frame(host, bg=C["card"])

        row = self._row(p)
        self._busy_btn(row, "New puzzle", self.new_play_game).pack(side="left", padx=(0, 6))
        Btn(row, "Restart", self.restart_play).pack(side="left", padx=(0, 6))
        self._busy_btn(row, "Let AI solve", self.ai_from_play, kind="primary").pack(side="left")

        row = self._row(p)
        Btn(row, "Undo", self.undo).pack(side="left", padx=(0, 6))
        Btn(row, "Hint", self.hint).pack(side="left", padx=(0, 6))
        Btn(row, "Check", self.check_play).pack(side="left", padx=(0, 6))
        Btn(row, "Delete cell", self.clear_selected_cell).pack(side="left")

        row = self._row(p, pady=(8, 4))
        self.play_filled_lbl = tk.Label(row, text="", font=(FONT, 12, "bold"), fg=C["text"], bg=C["card"])
        self.play_filled_lbl.pack(side="left")
        self.play_timer_lbl = tk.Label(row, text="", font=(FONT, 12, "bold"), fg=C["accent"], bg=C["card"])
        self.play_timer_lbl.pack(side="right")

        self._make_pad(p).pack(fill="x", pady=(10, 10))

        tk.Label(
            p,
            text=(
                "Click an empty cell and type 1-9. Duplicates in a row, column or box are rejected.\n\n"
                "Hint fills the selected cell from the solver's answer. Check marks any entry that "
                "differs from it. Ctrl+Z undoes."
            ),
            font=(FONT, 10), fg=C["muted"], bg=C["card"], justify="left", anchor="nw", wraplength=390,
        ).pack(fill="x")
        return p

    # ------------------------------------------------------------ mode / events
    def _bind_events(self):
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.bind("<KeyPress>", self._on_key_press)
        self.bind("<Control-z>", lambda _e: self.undo())
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_canvas_resize(self, event):
        self.status_label.configure(wraplength=max(200, event.width - 20))
        self.redraw()

    def _on_close(self):
        self.closing = True
        self.playing = False
        self.destroy()

    def say(self, text, color=None):
        self.status_var.set(text)
        self.status_label.configure(fg=color or C["text"])

    def _refresh_tabs(self):
        for key, btn in self.tab_buttons.items():
            btn.set_kind("primary" if key == self.mode else "ghost")

    def _show_panel(self):
        for panel in self.panels.values():
            panel.pack_forget()
        self.panels[self.mode].pack(fill="both", expand=True)
        self.panel_title.configure(text={"solver": "AI Solver", "enter": "Enter Board", "play": "Interactive Play"}[self.mode])
        if self.mode == "solver":
            self._sync_solver_ui()
        elif self.mode == "play":
            self._sync_play_ui()
        self._sync_busy()

    def set_mode(self, mode):
        if mode == self.mode:
            return
        if self.mode == "play":
            self._timer_pause()
        self.mode = mode
        self.playing = False
        self.selected = None
        self.bad = set()
        self.say("")
        if mode == "play":
            if self.play_ready:
                self._timer_resume()
            elif not self.busy:
                self.new_play_game()
        self._refresh_tabs()
        self._show_panel()
        self.redraw()

    def _sync_busy(self):
        state = "disabled" if self.busy else "normal"
        for b in self._busy_buttons:
            b.configure(state=state)

    def _run_job(self, message, work, on_done):
        """Run work() in a thread so the window never freezes, then on_done(result) in the Tk thread."""
        if self.busy:
            return
        self.busy = True
        self._sync_busy()
        self.say(message, C["muted"])

        def worker():
            error, result = None, None
            try:
                result = work()
            except Exception as exc:    # keep the UI alive whatever happens
                error = exc

            def finish():
                if self.closing:
                    return
                self.busy = False
                self._sync_busy()
                if error is not None:
                    self.say(f"Something went wrong: {error}", C["red"])
                else:
                    on_done(result)

            try:
                self.after(0, finish)
            except RuntimeError:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _generate(self, on_ready):
        def work():
            saved = (algorithms.MRV, algorithms.LCV)
            algorithms.MRV = algorithms.LCV = True      # generation is much faster with both on
            try:
                return algorithms.generate_grid()
            finally:
                algorithms.MRV, algorithms.LCV = saved

        self._run_job("Generating a puzzle...", work, on_ready)

    # ------------------------------------------------------------ solver mode
    def _clear_replay(self):
        self.replay = None
        self.playing = False
        self.run_info = None
        self._last_row = None
        self.trace_listbox.delete(0, tk.END)
        for var in self.stat_vars.values():
            var.set("-")

    def _load_solver_grid(self, grid):
        self._clear_replay()
        self.solver_grid = [row[:] for row in grid]
        self.selected = None
        self.bad = set()

    def new_solver_puzzle(self):
        def ready(game):
            self._load_solver_grid(game.grid)
            clues = 81 - sum(row.count(0) for row in self.solver_grid)
            self.say(f"New puzzle with {clues} clues. Press Solve with AI.", C["muted"])
            self._sync_solver_ui()
            self.redraw()

        self._generate(ready)

    def run_solver(self):
        if self.busy:
            return
        grid = [row[:] for row in self.solver_grid]
        flags = (algorithms.MRV, algorithms.LCV)

        def work():
            trace = []
            start = time.perf_counter()
            solution = algorithms.solve(grid, trace=trace)
            return solution, trace, (time.perf_counter() - start) * 1000

        def done(result):
            solution, trace, ms = result
            self._last_row = None
            self.replay = Replay(grid, trace)
            self.replay.seek(len(trace))
            self.playing = False
            self.run_info = {
                "solved": solution is not None, "ms": ms, "mrv": flags[0], "lcv": flags[1],
                "prune": self.replay.counts["prune"], "assign": self.replay.counts["assign"],
                "backtrack": self.replay.counts["backtrack"],
            }
            self.trace_listbox.delete(0, tk.END)
            if trace:
                self.trace_listbox.insert(tk.END, *[f"{i:6d}  {describe(e)}" for i, e in enumerate(trace, 1)])
                if len(trace) <= 3000:
                    for i, e in enumerate(trace):
                        self.trace_listbox.itemconfig(i, fg=EVENT_FG.get(e[0], C["text"]))
            self._sync_solver_ui()
            if solution is None:
                self.say("This board has no solution.", C["red"])
            else:
                self.say(f"Solved in {ms:.1f} ms. Scrub, step or play to watch how.", C["green"])
            self.redraw()

        self._run_job("AI is solving...", work, done)

    def toggle_domains(self):
        self.show_domains = not self.show_domains
        self._sync_solver_ui()
        self.redraw()

    def _flags_changed(self):
        self._clear_replay()
        self._sync_solver_ui()
        self.say("Heuristics changed. Press Solve with AI to run again.", C["muted"])
        self.redraw()

    def toggle_mrv(self):
        if self.busy:
            return
        algorithms.MRV = not algorithms.MRV
        self._flags_changed()

    def toggle_lcv(self):
        if self.busy:
            return
        algorithms.LCV = not algorithms.LCV
        self._flags_changed()

    def set_speed_level(self, level):
        self.speed_level = int(clamp(level, 0, len(SPEED_LEVELS) - 1))
        self._sync_solver_ui()

    def speed(self):
        return SPEED_LEVELS[self.speed_level][1]

    def _replay_changed(self):
        self._sync_solver_ui()
        self._narrate()
        self.redraw()

    def _narrate(self):
        rp = self.replay
        if rp is None:
            return
        if rp.last is None:
            self.say("Start of trace: only the original clues.", C["muted"])
        else:
            self.say(describe(rp.last), EVENT_FG.get(rp.last[0], C["text"]))

    def play_pause(self):
        if self.replay is None:
            return
        if self.playing:
            self.playing = False
        else:
            if self.replay.pos >= len(self.replay.trace):
                self.replay.reset()
            self.playing = True
        self._sync_solver_ui()

    def step(self):
        if self.replay is not None:
            self.playing = False
            self.replay.forward()
            self._replay_changed()

    def back(self):
        if self.replay is not None:
            self.playing = False
            self.replay.seek(self.replay.pos - 1)
            self._replay_changed()

    def next_guess(self):
        if self.replay is not None:
            self.playing = False
            self.replay.next_guess()
            self._replay_changed()

    def to_end(self):
        if self.replay is not None:
            self.playing = False
            self.replay.seek(len(self.replay.trace))
            self._replay_changed()

    def reset_replay(self):
        if self.replay is not None:
            self.playing = False
            self.replay.seek(0)
            self._replay_changed()

    def _on_scrub(self, val):
        if self._scrubbing and self.replay is not None:
            self.playing = False
            self.replay.seek(int(float(val)))
            self._replay_changed()

    def _on_scrub_release(self, _event):
        self._scrubbing = False

    def _on_trace_select(self, _event):
        sel = self.trace_listbox.curselection()
        if self.replay is not None and sel:
            self.playing = False
            self.replay.seek(sel[0] + 1)
            self._replay_changed()

    def _paint_row(self, idx, current):
        kind = self.replay.trace[idx][0]
        self.trace_listbox.itemconfig(idx, bg="#dfe8fb" if current else C["log_bg"], fg=EVENT_FG.get(kind, C["text"]))

    def _sync_solver_ui(self):
        for btn, label, on in (
            (self.btn_domains, "Candidates", self.show_domains),
            (self.btn_mrv, "MRV", algorithms.MRV),
            (self.btn_lcv, "LCV", algorithms.LCV),
        ):
            btn.configure(text=f"{label}: {'on' if on else 'off'}")
            btn.set_kind("primary" if on else "neutral")

        for idx, btn in enumerate(self.speed_buttons):
            btn.set_kind("primary" if idx == self.speed_level else "neutral")

        clues = 81 - sum(row.count(0) for row in self.solver_grid)
        info = self.run_info
        if info is None:
            self.solver_info_lbl.configure(text=f"{clues} clues. Solve with AI to record the search.")
        elif not info["solved"]:
            self.solver_info_lbl.configure(text=f"{clues} clues. No solution exists.")
        elif info["assign"] == 0:
            self.solver_info_lbl.configure(text=f"{clues} clues. Solved by AC-3 alone, no guessing needed.")
        else:
            self.solver_info_lbl.configure(text=f"{clues} clues. AC-3 + search with MRV {'on' if info['mrv'] else 'off'}, LCV {'on' if info['lcv'] else 'off'}.")

        if info is not None:
            self.stat_vars["time"].set(f"{info['ms']:.1f} ms")
            self.stat_vars["guesses"].set(str(info["assign"]))
            self.stat_vars["backtracks"].set(str(info["backtrack"]))
            self.stat_vars["prunes"].set(str(info["prune"]))

        has = self.replay is not None
        for b in self.replay_buttons:
            b.configure(state="normal" if has else "disabled")
        self.scrub_scale.state(["!disabled"] if has else ["disabled"])

        if not has:
            self.btn_play_pause.configure(text="Play")
            self.pos_lbl.configure(text="No trace yet.")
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
            text=f"Pruned {rp.counts['prune']}   Guesses {rp.counts['assign']}   "
                 f"Backtracks {rp.counts['backtrack']}   Depth {len(rp.stack)}"
        )

        if self._last_row is not None and self._last_row < total and total <= 3000:
            self._paint_row(self._last_row, False)
        self._last_row = None
        if rp.pos > 0 and total <= 3000:
            self._paint_row(rp.pos - 1, True)
            self._last_row = rp.pos - 1
        if rp.pos > 0:
            self.trace_listbox.see(rp.pos - 1)

    # ------------------------------------------------------------ enter mode
    def check_entry(self):
        self.bad = find_conflicts(self.entry)
        self.redraw()
        if self.bad:
            self.say("Invalid board: equal numbers share a row, column or box (red cells).", C["red"])
            return False
        if algorithms.solve(self.entry) is None:
            self.say("The clues don't clash, but this board has no solution.", C["red"])
            return False
        self.say("Valid board, and a solution exists.", C["green"])
        return True

    def solve_entry(self):
        if self.busy or not self.check_entry():
            return
        self._load_solver_grid(self.entry)
        self.set_mode("solver")
        self.run_solver()

    def play_entry(self):
        if self.busy or not self.check_entry():
            return
        self._start_play(game_from_grid(self.entry))
        self.set_mode("play")
        self.say("Board loaded. Click a cell and type 1-9.", C["muted"])

    def clear_entry(self):
        self.entry = [[0] * 9 for _ in range(9)]
        self.bad = set()
        self.say("")
        self.redraw()

    def load_string(self):
        text = [ch for ch in self.paste_var.get() if ch in "0123456789."]
        if len(text) != 81:
            self.say(f"Expected 81 characters, found {len(text)}.", C["red"])
            return
        digits = [0 if ch == "." else int(ch) for ch in text]
        self.entry = [digits[r * 9:(r + 1) * 9] for r in range(9)]
        self.bad = set()
        self.say("Board loaded. Press Validate.", C["muted"])
        self.redraw()

    # ------------------------------------------------------------ play mode
    def new_play_game(self):
        def ready(game):
            self._start_play(game)
            self.say("Click an empty cell and type 1-9.", C["muted"])

        self._generate(ready)

    def _start_play(self, game):
        self.game = game
        self.play_ready = True
        self.play_done = False
        self.play_solution = None
        self.undo_stack = []
        self.bad = set()
        self.selected = None
        self.t_elapsed = 0.0
        self.t_start = time.perf_counter()
        self._sync_play_ui()
        self.redraw()

    def restart_play(self):
        if self.play_ready:
            self._start_play(game_from_grid(givens_grid(self.game)))
            self.say("Board restarted.", C["muted"])

    def ai_from_play(self):
        if self.busy or not self.play_ready:
            return
        self._load_solver_grid(givens_grid(self.game))
        self.set_mode("solver")
        self.run_solver()

    def _solution(self):
        if self.play_solution is None:
            self.play_solution = algorithms.solve(givens_grid(self.game))
        return self.play_solution

    def _timer_pause(self):
        if self.t_start is not None:
            self.t_elapsed += time.perf_counter() - self.t_start
            self.t_start = None

    def _timer_resume(self):
        if self.play_ready and not self.play_done and self.t_start is None:
            self.t_start = time.perf_counter()

    def _elapsed(self):
        extra = time.perf_counter() - self.t_start if self.t_start is not None else 0.0
        return self.t_elapsed + extra

    def _sync_play_ui(self):
        if self.mode != "play":
            return
        self.play_filled_lbl.configure(text=f"Filled {self.game.filled} / 81")
        secs = int(self._elapsed())
        self.play_timer_lbl.configure(text=f"{secs // 60:02d}:{secs % 60:02d}")

    def _play_place(self, cell, value):
        """Place value (1-9) in a play cell through Game; returns True when it was accepted."""
        r, c = cell
        if cell in self.game.givens:
            self.say("That cell is a given clue and cannot be changed.", C["red"])
            return False
        old = self.game.grid[r][c]
        if old == value:
            return True

        dup = self.game.get_duplicate(cell, value)
        if dup is not None:
            where = "row" if dup[0] == r else "column" if dup[1] == c else "3x3 box"
            self.bad = {cell, dup}
            self.say(f"{value} is already in this {where} ({cell_name(dup)}).", C["red"])
            self.redraw()
            return False

        self.game.validate_human_input(cell, value)
        self.undo_stack.append((cell, old, value))
        self.bad = set()
        return True

    def _after_play_change(self, message):
        self._sync_play_ui()
        if self.game.check_finished():
            self.play_done = True
            self._timer_pause()
            self._sync_play_ui()
            self.say(f"Solved in {self.play_timer_lbl.cget('text')}! Every row, column and box is valid.", C["green"])
        else:
            self.say(message, C["green"])
        self.redraw()

    def undo(self):
        if self.mode != "play" or not self.undo_stack:
            return
        cell, old, _new = self.undo_stack.pop()
        if self.game.grid[cell[0]][cell[1]] != 0:
            self.game.remove_number(cell)
        if old:
            self.game.place_number(cell, old)
        if self.play_done:
            self.play_done = False
            self._timer_resume()
        self.bad = set()
        self.selected = cell
        self._sync_play_ui()
        self.say(f"Undid change at {cell_name(cell)}.", C["muted"])
        self.redraw()

    def hint(self):
        if self.mode != "play" or not self.play_ready or self.play_done:
            return
        cell = self.selected
        if cell is None or cell in self.game.givens:
            empties = [c for c in ALL_CELLS if self.game.grid[c[0]][c[1]] == 0]
            if not empties:
                self.say("No empty cells left to hint.", C["muted"])
                return
            cell = empties[0]
        solution = self._solution()
        if solution is None:
            self.say("Couldn't find a solution for this board.", C["red"])
            return
        value = solution[cell[0]][cell[1]]
        self.selected = cell
        if self.game.grid[cell[0]][cell[1]] == value:
            self.say(f"{cell_name(cell)} is already correct.", C["muted"])
            self.redraw()
        elif self._play_place(cell, value):
            self._after_play_change(f"Hint: {value} goes at {cell_name(cell)}.")
        else:
            self.say(f"The right value is {value}, but one of your other entries blocks it. Try Check.", C["red"])

    def check_play(self):
        if self.mode != "play" or not self.play_ready:
            return
        solution = self._solution()
        if solution is None:
            return
        self.bad = {
            cell for cell in ALL_CELLS
            if cell not in self.game.givens and self.game.grid[cell[0]][cell[1]] not in (0, solution[cell[0]][cell[1]])
        }
        if self.bad:
            self.say(f"{len(self.bad)} entr{'y is' if len(self.bad) == 1 else 'ies are'} wrong (red).", C["red"])
        else:
            self.say("Everything you've entered so far is correct.", C["green"])
        self.redraw()

    # ------------------------------------------------------------ input
    def _board_geometry(self):
        w = max(1, self.canvas.winfo_width())
        h = max(1, self.canvas.winfo_height())
        size = max(270, min(w, h) - 40)
        cp = size / 9.0
        return (w - size) / 2.0, (h - size) / 2.0, cp, size

    def _on_canvas_click(self, event):
        self.focus_set()
        ox, oy, cp, bp = self._board_geometry()
        if ox <= event.x < ox + bp and oy <= event.y < oy + bp:
            self.selected = (int(clamp((event.y - oy) // cp, 0, 8)), int(clamp((event.x - ox) // cp, 0, 8)))
            if self.mode == "solver":
                values = sorted(self._domain_of(self.selected))
                shown = " ".join(map(str, values)) if values else "none"
                self.say(f"{cell_name(self.selected)} candidates: {shown}", C["muted"])
            self.redraw()

    def _domain_of(self, cell):
        if self.replay is not None:
            return self.replay.domains[cell]
        domains, _ = make_domains(self.solver_grid)
        return domains[cell]

    def clear_selected_cell(self):
        cell = self.selected
        if cell is None:
            return
        r, c = cell
        if self.mode == "enter":
            self.entry[r][c] = 0
            self.bad = set()
            self.redraw()
        elif self.mode == "play":
            if cell in self.game.givens:
                self.say("That cell is a given clue and cannot be removed.", C["red"])
                return
            old = self.game.grid[r][c]
            if self.game.remove_number(cell) is not None:
                self.undo_stack.append((cell, old, 0))
                self.bad = set()
                self._after_play_change(f"Cleared {cell_name(cell)}.")

    def type_digit(self, value):
        if self.selected is None or self.mode == "solver":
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
        elif self.play_ready and not self.play_done:
            if self._play_place(cell, value):
                self._after_play_change(f"{value} placed at {cell_name(cell)}.")

    def move_selection(self, dr, dc):
        if self.selected is None:
            self.selected = (0, 0)
        else:
            r, c = self.selected
            self.selected = (int(clamp(r + dr, 0, 8)), int(clamp(c + dc, 0, 8)))
        self.redraw()

    def _on_key_press(self, event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Listbox)):
            return
        key = event.keysym
        if self.mode == "solver":
            if key == "space":
                self.play_pause()
            elif key == "Right":
                self.step()
            elif key == "Left":
                self.back()
            return
        moves = {"Up": (-1, 0), "Down": (1, 0), "Left": (0, -1), "Right": (0, 1)}
        if key in moves:
            self.move_selection(*moves[key])
        elif key in ("BackSpace", "Delete"):
            self.clear_selected_cell()
        elif event.char and event.char in "0123456789":
            self.type_digit(int(event.char))

    # ------------------------------------------------------------ animation
    def _tick(self):
        if self.closing:
            return
        if self.playing and self.replay is not None:
            self.accum += 0.016 * self.speed()
            steps = int(self.accum)
            self.accum -= steps
            moved = False
            for _ in range(steps):
                if not self.replay.forward():
                    break
                moved = True
            finished = self.replay.pos >= len(self.replay.trace)
            if finished:
                self.playing = False
            if moved or finished:
                self._replay_changed()
        if self.mode == "play" and self.play_ready and not self.play_done:
            self._sync_play_ui()
        self.after(16, self._tick)

    # ------------------------------------------------------------ drawing
    def _value_at(self, cell):
        r, c = cell
        if self.mode == "enter":
            return self.entry[r][c]
        if self.mode == "play":
            return self.game.grid[r][c]
        if self.replay is None:
            return self.solver_grid[r][c]
        dom = self.replay.domains[cell]
        return next(iter(dom)) if len(dom) == 1 else 0

    def redraw(self):
        cv = self.canvas
        cv.delete("all")
        ox, oy, cp, bp = self._board_geometry()
        m = 8
        cv.create_rectangle(ox - m, oy - m, ox + bp + m, oy + bp + m, fill=C["card"], outline=C["line"])

        sel = self.selected
        sel_val = self._value_at(sel) if sel else 0
        last = None
        guess_cells = set()
        if self.mode == "solver" and self.replay is not None:
            guess_cells = {entry[0] for entry in self.replay.stack}
            if self.replay.last is not None and self.replay.last[1] is not None:
                last = self.replay.last

        f_big = (FONT, max(14, int(cp * 0.54)), "bold")
        f_reg = (FONT, max(14, int(cp * 0.54)))
        f_small = (FONT, max(7, int(cp * 0.19)), "bold")

        for cell in ALL_CELLS:
            r, c = cell
            x0, y0 = ox + c * cp, oy + r * cp
            x1, y1 = x0 + cp, y0 + cp
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            value = self._value_at(cell)

            fill = C["tint"] if (r // 3 + c // 3) % 2 else C["card"]
            if sel is not None:
                if cell in NEIGHBOURS[sel]:
                    fill = C["peer"]
                if sel_val and value == sel_val:
                    fill = C["same"]
                if cell == sel:
                    fill = C["selected"]
            if last is not None and cell == last[1]:
                fill = EVENT_BG.get(last[0], fill)
            if cell in self.bad:
                fill = C["bad"]
            cv.create_rectangle(x0, y0, x1, y1, fill=fill, outline="")

            if cell in guess_cells:
                cv.create_rectangle(x0 + 2, y0 + 2, x1 - 2, y1 - 2, outline=C["green"], width=2)

            if self.mode == "solver":
                if self.replay is None:
                    if value:
                        cv.create_text(cx, cy, text=str(value), font=f_big, fill=C["text"])
                    continue
                dom = self.replay.domains[cell]
                if len(dom) == 1:
                    given = self.solver_grid[r][c] != 0
                    guess = cell in guess_cells
                    color = C["text"] if given else C["green"] if guess else C["accent"]
                    cv.create_text(cx, cy, text=str(value), font=f_big if given or guess else f_reg, fill=color)
                elif not dom:
                    cv.create_text(cx, cy, text="X", font=f_big, fill=C["red"])
                elif self.show_domains:
                    for d in dom:
                        px = x0 + ((d - 1) % 3 + 0.5) * cp / 3
                        py = y0 + ((d - 1) // 3 + 0.5) * cp / 3
                        cv.create_text(px, py, text=str(d), font=f_small, fill="#6b7488")
            elif value:
                given = self.mode == "enter" or cell in self.game.givens
                cv.create_text(cx, cy, text=str(value), font=f_big if given else f_reg, fill=C["text"] if given else C["user"])

        for i in range(10):
            thick = i % 3 == 0
            color = C["thick"] if thick else C["line"]
            width = 3 if thick else 1
            off = i * cp
            cv.create_line(ox, oy + off, ox + bp, oy + off, fill=color, width=width)
            cv.create_line(ox + off, oy, ox + off, oy + bp, fill=color, width=width)


if __name__ == "__main__":
    SudokuApp().mainloop()
