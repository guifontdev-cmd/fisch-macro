import argparse
import os
import platform
import queue
import threading
import time
from datetime import datetime
import mss
import mss.tools
import numpy as np
from pynput import keyboard
from pynput.mouse import Button, Controller as MouseController

try:
    import tkinter as tk
    HAS_TK = True
except ImportError:
    HAS_TK = False


def enable_windows_dpi_awareness():
    """Garante coordenadas reais em pixels no Windows com escala > 100%."""
    if platform.system() != "Windows":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ================= PERFIS PREDEFINIDOS =================
PROFILES = {
    "fast": {
        "label": "Rápido / Clams (Roslit)",
        "cast_hold": 0.40,
        "post_cast_wait": 0.20,
        "shake_interval": 0.06,
        "shake_timeout": 10.0,
        "post_catch_wait": 0.45,
        "minigame_end_delay": 0.25,
        "minigame_timeout": 90.0,
        "stuck_bar_timeout": 15.0,
        "rod_control": 0.20,
        "kp_deadzone": 3.0,
        "kd_gain": 1.5,
    },
    "general": {
        "label": "Geral / Hard (Boss / -90%)",
        "cast_hold": 0.75,
        "post_cast_wait": 0.40,
        "shake_interval": 0.10,
        "shake_timeout": 12.0,
        "post_catch_wait": 0.85,
        "minigame_end_delay": 0.40,
        "minigame_timeout": 120.0,
        "stuck_bar_timeout": 15.0,
        "rod_control": 0.20,
        "kp_deadzone": 3.0,
        "kd_gain": 1.5,
    },
}

SHAKE_FAILS_BEFORE_CHECK = 2
RECONNECT_WAIT = 60.0
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "fisch_macro.log")
DEBUG_IMG_PATH = os.path.join(BASE_DIR, "fisch_debug_shake.png")

# ================= ESTADO GLOBAL =================
mouse = MouseController()
kb = keyboard.Controller()

config = dict(PROFILES["fast"])
config_lock = threading.Lock()

selected_monitor = 1
running = False
should_exit = False
holding_click = False

cycle_count = 0
session_start = None
ui_log_queue: "queue.Queue[str]" = queue.Queue()


def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    ui_log_queue.put(line)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def get_cfg():
    with config_lock:
        return dict(config)


def apply_profile(profile_key: str):
    if profile_key not in PROFILES:
        return
    with config_lock:
        config.update(PROFILES[profile_key])
    log(f"[CFG] Perfil aplicado: {PROFILES[profile_key]['label']}")


def set_click(hold: bool):
    global holding_click
    if hold and not holding_click:
        mouse.press(Button.left)
        holding_click = True
    elif not hold and holding_click:
        mouse.release(Button.left)
        holding_click = False


def toggle_running():
    global running, session_start
    running = not running
    if running and session_start is None:
        session_start = time.time()
    if not running:
        set_click(False)
    log(f"[MACRO] {'ATIVADO' if running else 'PAUSADO'}")


def stop_macro():
    global running, should_exit
    running = False
    should_exit = True
    set_click(False)
    log("[MACRO] Encerrando...")


def on_press(key):
    if key == keyboard.Key.f6:
        toggle_running()
    elif key == keyboard.Key.f7:
        stop_macro()
        return False


def largest_contiguous_rows(rows, max_gap: int = 2):
    """Retorna o maior bloco contíguo de linhas Y, ignorando textos/partículas isoladas."""
    if len(rows) == 0:
        return rows
    groups = []
    cur = [rows[0]]
    for r in rows[1:]:
        if r - cur[-1] <= max_gap:
            cur.append(r)
        else:
            groups.append(cur)
            cur = [r]
    groups.append(cur)
    return np.array(max(groups, key=len))


def detect_minigame(sct, monitor_region, scale_x: float, scale_y: float):
    """
    Analisa a região inferior central da tela (adaptável a qualquer resolução).
    Retorna (ativo, bar_x, fish_x)
    """
    raw = np.array(sct.grab(monitor_region))[:, :, :3]  # BGR
    white_mask = (raw[:, :, 0] > 230) & (raw[:, :, 1] > 230) & (raw[:, :, 2] > 230)

    min_row_w = max(7, int(7 * scale_x))
    min_bar_h = max(6, int(6 * scale_y))
    bar_rows = largest_contiguous_rows(
        np.where(white_mask.sum(axis=1) >= min_row_w)[0],
        max_gap=max(2, int(2 * scale_y)),
    )
    if len(bar_rows) < min_bar_h:
        return False, None, None

    y_min, y_max = int(bar_rows.min()), int(bar_rows.max()) + 1
    strip_mask = white_mask[y_min:y_max, :]
    active_white_cols = np.where(strip_mask.sum(axis=0) >= max(4, (y_max - y_min) // 2))[0]

    if len(active_white_cols) < min_row_w:
        return False, None, None

    bar_x = float(np.mean(active_white_cols))
    strip = raw[y_min:y_max, :, :]

    non_white = ~strip_mask
    if non_white.any() and float(strip[non_white].mean()) > 130.0:
        return False, None, None

    brightness = strip.astype(np.int16).sum(axis=2)  # 0..765
    dark_mask = brightness < 240
    dark_cols = dark_mask.sum(axis=0)
    target_cols = np.where(dark_cols >= max(2, (y_max - y_min) // 3))[0]

    if len(target_cols) > 0:
        fish_x = float(np.mean(target_cols))
    else:
        fish_x = float(np.argmin(brightness.mean(axis=0)))

    return True, bar_x, fish_x


def do_shake_step():
    kb.press(keyboard.Key.enter)
    kb.release(keyboard.Key.enter)


def is_rod_equipped(sct, slot1_region):
    """Verifica se o slot 1 da hotbar tem a borda branca de item equipado."""
    raw = np.array(sct.grab(slot1_region))[:, :, :3]
    white = (raw[:, :, 0] > 230) & (raw[:, :, 1] > 230) & (raw[:, :, 2] > 230)
    min_white_cols = int(slot1_region["width"] * 0.55)
    return bool(white.sum(axis=1).max() >= min_white_cols)


def equip_rod_if_needed(sct, slot1_region):
    """Equipa a vara no slot 1 apenas se ela não estiver equipada."""
    if not is_rod_equipped(sct, slot1_region):
        log("[!] Vara (slot 1) não está equipada. Apertando '1' para equipar...")
        kb.press("1")
        kb.release("1")
        time.sleep(0.5)
        return True
    return False


def check_and_reconnect(sct, mon, W, H, scale_x: float, scale_y: float):
    """
    Detecta o popup central de desconexão/inatividade do Roblox (PT-BR/EN)
    e clica no botão branco 'Reconectar'.
    """
    modal_top_region = {
        "left": mon["left"] + int(W * 0.32),
        "top": mon["top"] + int(H * 0.36),
        "width": int(W * 0.36),
        "height": int(H * 0.14),
    }
    raw_top = np.array(sct.grab(modal_top_region))[:, :, :3].astype(np.int16)
    ch_max = raw_top.max(axis=2)
    ch_min = raw_top.min(axis=2)
    dark_gray = (ch_min >= 30) & (ch_max <= 90) & ((ch_max - ch_min) <= 15)
    if float(dark_gray.mean()) < 0.55:
        return False

    btn_region = {
        "left": mon["left"] + int(W * 0.32),
        "top": mon["top"] + int(H * 0.51),
        "width": int(W * 0.36),
        "height": int(H * 0.15),
    }
    raw_btn = np.array(sct.grab(btn_region))[:, :, :3]
    white = (raw_btn[:, :, 0] > 230) & (raw_btn[:, :, 1] > 230) & (raw_btn[:, :, 2] > 230)

    min_btn_w = max(25, int(45 * scale_x))
    min_btn_h = max(10, int(15 * scale_y))
    white_rows = np.where(white.sum(axis=1) >= min_btn_w)[0]
    white_cols = np.where(white.sum(axis=0) >= min_btn_h)[0]
    if len(white_rows) < min_btn_h or len(white_cols) < min_btn_w:
        return False

    y0, y1 = int(white_rows.min()), int(white_rows.max()) + 1
    x0, x1 = int(white_cols.min()), int(white_cols.max()) + 1
    box = white[y0:y1, x0:x1]
    if box.size == 0 or float(box.mean()) < 0.60:
        return False

    click_x = btn_region["left"] + (x0 + x1) // 2
    click_y = btn_region["top"] + (y0 + y1) // 2
    log(f"[!] Tela de desconexão detectada! Clicando em Reconectar ({click_x}, {click_y})...")
    mouse.position = (click_x, click_y)
    time.sleep(0.1)
    mouse.click(Button.left, 1)

    waited = 0.0
    while waited < RECONNECT_WAIT and running and not should_exit:
        time.sleep(0.25)
        waited += 0.25

    if running and not should_exit:
        kb.press(keyboard.Key.space)
        kb.release(keyboard.Key.space)
        time.sleep(1.0)
    return True


def diagnose_shake_failure(sct, mon, bar_region, slot1_region, scale_x, scale_y, streak, save_screenshot=False):
    """Registra métricas da região da barra e salva captura em falhas seguidas de shake."""
    raw = np.array(sct.grab(bar_region))[:, :, :3]
    white_mask = (raw[:, :, 0] > 230) & (raw[:, :, 1] > 230) & (raw[:, :, 2] > 230)
    min_row_w = max(7, int(7 * scale_x))
    bar_rows = largest_contiguous_rows(
        np.where(white_mask.sum(axis=1) >= min_row_w)[0],
        max_gap=max(2, int(2 * scale_y)),
    )
    active_white_cols = np.array([], dtype=np.int64)

    nw_mean_str = "n/a"
    if len(bar_rows) > 0:
        y_min, y_max = int(bar_rows.min()), int(bar_rows.max()) + 1
        strip_mask = white_mask[y_min:y_max, :]
        active_white_cols = np.where(strip_mask.sum(axis=0) >= max(4, (y_max - y_min) // 2))[0]
        strip = raw[y_min:y_max, :, :]
        non_white = ~strip_mask
        if non_white.any():
            nw_mean_str = f"{float(strip[non_white].mean()):.1f}"

    rod_ok = is_rod_equipped(sct, slot1_region)
    log(
        f"[DIAG] Shake streak={streak} | white_cols={len(active_white_cols)} "
        f"| non_white_mean={nw_mean_str} | rod_equipped={rod_ok}"
    )

    if save_screenshot:
        try:
            shot = sct.grab(mon)
            mss.tools.to_png(shot.rgb, shot.size, output=DEBUG_IMG_PATH)
            log(f"[DIAG] Screenshot salvo em {DEBUG_IMG_PATH}")
        except Exception as e:
            log(f"[DIAG] Falha ao salvar screenshot: {e}")


def recover_stuck_shake(sct, mon, bar_region, W, H, scale_x, scale_y, slot1_region, streak):
    """Recuperação escalonada quando o shake falha repetidamente."""
    diagnose_shake_failure(
        sct,
        mon,
        bar_region,
        slot1_region,
        scale_x,
        scale_y,
        streak,
        save_screenshot=(streak == 4 or streak % 12 == 0),
    )
    log(f"[!] {streak} timeouts seguidos no shake. Resetando foco e vara...")
    if is_rod_equipped(sct, slot1_region):
        kb.press("1")
        kb.release("1")
        time.sleep(0.35)
        if not running or should_exit:
            return

    mouse.position = (mon["left"] + W // 2, mon["top"] + int(H * 0.25))
    time.sleep(0.1)
    if not running or should_exit:
        return
    mouse.click(Button.left, 1)
    time.sleep(0.25)
    if not running or should_exit:
        return
    equip_rod_if_needed(sct, slot1_region)


def compute_regions(mon):
    W, H = mon["width"], mon["height"]
    scale_x = W / 800.0
    scale_y = H / 600.0
    bar_region = {
        "left": mon["left"] + int(W * 0.28),
        "top": mon["top"] + int(H * 0.79),
        "width": int(W * 0.44),
        "height": int(H * 0.075),
    }
    slot1_region = {
        "left": mon["left"] + int(W * 0.156),
        "top": mon["top"] + int(H * 0.883),
        "width": int(W * 0.081),
        "height": max(9, int(H * 0.015)),
    }
    return W, H, scale_x, scale_y, bar_region, slot1_region


def macro_loop():
    global running, should_exit, cycle_count, session_start

    sct = mss.MSS()
    mon_idx = min(max(1, selected_monitor), len(sct.monitors) - 1)
    mon = sct.monitors[mon_idx]
    W, H, scale_x, scale_y, bar_region, slot1_region = compute_regions(mon)

    log(f"SO: {platform.system()} | Monitor #{mon_idx}: {W}x{H} (escala {scale_x:.2f}x)")
    if platform.system() == "Linux" and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        log("[AVISO] Sessão Wayland detectada: captura/input global pode falhar. Prefira X11.")
    log(f"Log: {LOG_PATH}")
    log("F6 -> Iniciar / Pausar | F7 -> Sair")

    consecutive_shake_timeouts = 0
    shake_fail_streak = 0

    try:
        while not should_exit:
            if not running:
                time.sleep(0.1)
                continue

            if session_start is None:
                session_start = time.time()

            # Atualiza região caso usuário mude de monitor em runtime
            target_idx = min(max(1, selected_monitor), len(sct.monitors) - 1)
            if target_idx != mon_idx:
                mon_idx = target_idx
                mon = sct.monitors[mon_idx]
                W, H, scale_x, scale_y, bar_region, slot1_region = compute_regions(mon)
                log(f"[CFG] Monitor alterado para #{mon_idx}: {W}x{H}")

            cfg = get_cfg()
            try:
                # 1. Jogar a vara (Cast)
                log("[1/3] Jogando a vara...")
                set_click(True)
                time.sleep(cfg["cast_hold"])
                set_click(False)
                time.sleep(cfg["post_cast_wait"])

                if not running or should_exit:
                    continue

                # 2. Shake até o minigame começar
                log("[2/3] Fazendo shake (Enter)...")
                shake_start = time.time()
                minigame_started = False

                while running and not should_exit:
                    active, _, _ = detect_minigame(sct, bar_region, scale_x, scale_y)
                    if active:
                        minigame_started = True
                        break

                    do_shake_step()
                    time.sleep(cfg["shake_interval"])

                    if time.time() - shake_start > cfg["shake_timeout"]:
                        consecutive_shake_timeouts += 1
                        shake_fail_streak += 1
                        log(f"[!] Timeout no shake ({shake_fail_streak}x seguidos), rejogando a vara...")
                        reconnected = False
                        if consecutive_shake_timeouts >= SHAKE_FAILS_BEFORE_CHECK:
                            reconnected = check_and_reconnect(sct, mon, W, H, scale_x, scale_y)
                            if reconnected:
                                shake_fail_streak = 0
                            else:
                                equip_rod_if_needed(sct, slot1_region)
                            consecutive_shake_timeouts = 0
                        if not reconnected and shake_fail_streak >= 4 and shake_fail_streak % 4 == 0:
                            recover_stuck_shake(
                                sct, mon, bar_region, W, H, scale_x, scale_y, slot1_region, shake_fail_streak
                            )
                        break

                if not running or should_exit or not minigame_started:
                    continue

                consecutive_shake_timeouts = 0
                shake_fail_streak = 0

                # 3. Minigame (Pegar o peixe)
                log("[3/3] Pegando o peixe...")
                prev_bar_x = None
                minigame_start = time.time()
                last_seen = minigame_start
                last_moved_x = None
                last_moved_time = minigame_start
                move_thresh = 1.5 * scale_x

                while running and not should_exit:
                    now = time.time()
                    if now - minigame_start > cfg["minigame_timeout"]:
                        log("[!] Timeout no minigame, resetando ciclo...")
                        break

                    active, bar_x, fish_x = detect_minigame(sct, bar_region, scale_x, scale_y)
                    if active and bar_x is not None and fish_x is not None:
                        last_seen = now

                        stuck_limit = cfg["stuck_bar_timeout"] + max(0.0, cfg["rod_control"] - 0.25) * 15.0
                        if last_moved_x is None or abs(bar_x - last_moved_x) > move_thresh:
                            last_moved_x = bar_x
                            last_moved_time = now
                        elif (now - last_moved_time > stuck_limit) and (
                            bar_region["width"] * 0.10 < bar_x < bar_region["width"] * 0.90
                        ):
                            log("[!] Barra imóvel (falso positivo ou fim do minigame), resetando...")
                            break

                        vel = (bar_x - prev_bar_x) if prev_bar_x is not None else 0.0
                        prev_bar_x = bar_x

                        error = fish_x - bar_x
                        signal = error - (cfg["kd_gain"] * vel)
                        deadzone = (cfg["kp_deadzone"] + max(0.0, cfg["rod_control"] - 0.20) * 12.0) * scale_x

                        if signal > deadzone:
                            set_click(True)
                        elif signal < -deadzone:
                            set_click(False)
                    else:
                        if now - last_seen > cfg["minigame_end_delay"]:
                            break

                    time.sleep(0.012)

                set_click(False)
                if not running or should_exit:
                    continue

                cycle_count += 1
                elapsed = int(time.time() - session_start)
                hrs, rem = divmod(elapsed, 3600)
                mins = rem // 60
                log(f"[OK] Ciclo #{cycle_count} concluído! ({hrs}h{mins:02d}m rodando)")
                time.sleep(cfg["post_catch_wait"])

            except Exception as e:
                set_click(False)
                log(f"[ERRO] Falha recuperável ({type(e).__name__}: {e}). Reiniciando captura em 2s...")
                try:
                    sct.close()
                except Exception:
                    pass
                time.sleep(2.0)
                sct = mss.MSS()
                mon_idx = min(max(1, selected_monitor), len(sct.monitors) - 1)
                mon = sct.monitors[mon_idx]
                W, H, scale_x, scale_y, bar_region, slot1_region = compute_regions(mon)
    finally:
        set_click(False)
        try:
            sct.close()
        except Exception:
            pass


class FischMacroGUI:
    """Interface Tkinter enxuta para seleção de perfil, monitor, ajuste fino e monitoramento."""

    BG = "#12161f"
    CARD = "#1b2230"
    FG = "#e6edf3"
    MUTED = "#8b949e"
    ACCENT = "#2f81f7"
    GREEN = "#2ea043"
    RED = "#da3633"

    FIELDS = [
        ("cast_hold", "Cast (s)"),
        ("post_cast_wait", "Pós-Cast (s)"),
        ("post_catch_wait", "Pós-Peixe (s)"),
        ("minigame_end_delay", "Fim Barra (s)"),
        ("shake_interval", "Intervalo Shake (s)"),
        ("shake_timeout", "Timeout Shake (s)"),
        ("minigame_timeout", "Timeout Mini (s)"),
        ("stuck_bar_timeout", "Barra Presa (s)"),
        ("rod_control", "Control da Vara"),
        ("kp_deadzone", "KP Deadzone"),
        ("kd_gain", "KD Gain"),
    ]

    def __init__(self, initial_profile: str, monitor_count: int):
        self.root = tk.Tk()
        self.root.title("Fisch Macro")
        self.root.geometry("460x620")
        self.root.configure(bg=self.BG)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.profile_var = tk.StringVar(value=initial_profile)
        self.monitor_var = tk.StringVar(value=str(selected_monitor))
        self.monitor_count = monitor_count
        self.vars = {}
        self._build_ui()
        self._load_profile_into_fields(initial_profile)
        self._poll()

    def _build_ui(self):
        top = tk.Frame(self.root, bg=self.BG, padx=14, pady=10)
        top.pack(fill="x")

        tk.Label(top, text="Fisch Macro", font=("Sans", 14, "bold"), bg=self.BG, fg=self.FG).pack(side="left")

        self.status_lbl = tk.Label(
            top, text="PAUSADO", font=("Sans", 10, "bold"), bg=self.RED, fg="#ffffff", padx=10, pady=3
        )
        self.status_lbl.pack(side="right")

        stats = tk.Frame(self.root, bg=self.CARD, padx=12, pady=8)
        stats.pack(fill="x", padx=14, pady=(0, 8))
        self.stats_lbl = tk.Label(
            stats,
            text="Ciclos: 0   |   Taxa: 0 /h   |   Tempo: 00:00:00",
            font=("Monospace", 10),
            bg=self.CARD,
            fg=self.FG,
        )
        self.stats_lbl.pack()

        prof_frame = tk.LabelFrame(
            self.root,
            text=" Perfil de Pesca & Monitor ",
            bg=self.CARD,
            fg=self.FG,
            font=("Sans", 9, "bold"),
            padx=10,
            pady=6,
        )
        prof_frame.pack(fill="x", padx=14, pady=(0, 8))

        for key, data in PROFILES.items():
            tk.Radiobutton(
                prof_frame,
                text=data["label"],
                variable=self.profile_var,
                value=key,
                command=lambda k=key: self._on_select_profile(k),
                bg=self.CARD,
                fg=self.FG,
                selectcolor=self.BG,
                activebackground=self.CARD,
                activeforeground=self.FG,
                font=("Sans", 9),
            ).pack(anchor="w")

        mon_row = tk.Frame(prof_frame, bg=self.CARD)
        mon_row.pack(fill="x", pady=(4, 0))
        tk.Label(
            mon_row,
            text=f"Monitor (1..{self.monitor_count}):",
            bg=self.CARD,
            fg=self.MUTED,
            font=("Sans", 8),
        ).pack(side="left")
        tk.Spinbox(
            mon_row,
            from_=1,
            to=max(1, self.monitor_count),
            textvariable=self.monitor_var,
            width=4,
            bg=self.BG,
            fg=self.FG,
            relief="flat",
            font=("Monospace", 9),
        ).pack(side="left", padx=6)

        cfg_frame = tk.LabelFrame(
            self.root,
            text=" Parâmetros (editáveis) ",
            bg=self.CARD,
            fg=self.FG,
            font=("Sans", 9, "bold"),
            padx=10,
            pady=6,
        )
        cfg_frame.pack(fill="x", padx=14, pady=(0, 8))

        for idx, (key, label) in enumerate(self.FIELDS):
            r, c = divmod(idx, 2)
            cell = tk.Frame(cfg_frame, bg=self.CARD)
            cell.grid(row=r, column=c, sticky="ew", padx=6, pady=2)
            cfg_frame.columnconfigure(c, weight=1)

            tk.Label(cell, text=label, bg=self.CARD, fg=self.MUTED, font=("Sans", 8), width=16, anchor="w").pack(
                side="left"
            )
            var = tk.StringVar()
            self.vars[key] = var
            tk.Entry(
                cell,
                textvariable=var,
                width=7,
                bg=self.BG,
                fg=self.FG,
                insertbackground=self.FG,
                relief="flat",
                font=("Monospace", 9),
            ).pack(side="right")

        btns = tk.Frame(self.root, bg=self.BG, padx=14)
        btns.pack(fill="x", pady=(0, 8))

        tk.Button(
            btns,
            text="Iniciar / Pausar (F6)",
            command=toggle_running,
            bg=self.GREEN,
            fg="#ffffff",
            relief="flat",
            font=("Sans", 9, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left", expand=True, fill="x", padx=(0, 4))

        tk.Button(
            btns,
            text="Aplicar Configs",
            command=self._apply_fields,
            bg=self.ACCENT,
            fg="#ffffff",
            relief="flat",
            font=("Sans", 9, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left", expand=True, fill="x", padx=4)

        tk.Button(
            btns,
            text="Sair (F7)",
            command=self._on_close,
            bg=self.RED,
            fg="#ffffff",
            relief="flat",
            font=("Sans", 9, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left", expand=True, fill="x", padx=(4, 0))

        log_frame = tk.Frame(self.root, bg=self.CARD, padx=6, pady=6)
        log_frame.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self.log_box = tk.Text(
            log_frame,
            bg=self.BG,
            fg=self.FG,
            font=("Monospace", 8),
            relief="flat",
            state="disabled",
            wrap="word",
        )
        self.log_box.pack(fill="both", expand=True)

    def _load_profile_into_fields(self, key: str):
        data = PROFILES[key]
        for field_key, _ in self.FIELDS:
            self.vars[field_key].set(str(data[field_key]))

    def _on_select_profile(self, key: str):
        apply_profile(key)
        self._load_profile_into_fields(key)

    def _apply_fields(self):
        global selected_monitor
        updated = {}
        try:
            for field_key, label in self.FIELDS:
                val = float(self.vars[field_key].get().replace(",", "."))
                if val < 0:
                    raise ValueError(f"{label} negativo")
                updated[field_key] = val
            mon_val = int(self.monitor_var.get())
            if mon_val < 1:
                raise ValueError("Monitor inválido")
        except ValueError as e:
            log(f"[ERRO] Valor inválido nos parâmetros ({e}).")
            return

        selected_monitor = mon_val
        with config_lock:
            config.update(updated)
        log("[CFG] Parâmetros personalizados aplicados.")

    def _poll(self):
        if should_exit:
            self.root.destroy()
            return

        if running:
            self.status_lbl.config(text="RODANDO", bg=self.GREEN)
        else:
            self.status_lbl.config(text="PAUSADO", bg=self.RED)

        elapsed = int(time.time() - session_start) if session_start else 0
        hrs, rem = divmod(elapsed, 3600)
        mins, secs = divmod(rem, 60)
        rate = int((cycle_count / elapsed) * 3600) if elapsed >= 5 else 0
        self.stats_lbl.config(
            text=f"Ciclos: {cycle_count}   |   Taxa: {rate} /h   |   Tempo: {hrs:02d}:{mins:02d}:{secs:02d}"
        )

        flushed = False
        while not ui_log_queue.empty():
            line = ui_log_queue.get_nowait()
            if not flushed:
                self.log_box.config(state="normal")
                flushed = True
            self.log_box.insert("end", line + "\n")
        if flushed:
            lines_count = int(self.log_box.index("end-1c").split(".")[0])
            if lines_count > 250:
                self.log_box.delete("1.0", f"{lines_count - 200}.0")
            self.log_box.see("end")
            self.log_box.config(state="disabled")

        self.root.after(120, self._poll)

    def _on_close(self):
        stop_macro()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def init_log():
    try:
        with open(LOG_PATH, "w", encoding="utf-8") as f:
            f.write(f"=== Sessão iniciada em {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===\n")
    except OSError:
        pass


def main():
    global selected_monitor
    enable_windows_dpi_awareness()

    parser = argparse.ArgumentParser(description="Fisch AFK Macro (Multi-Resolução / Multi-SO)")
    parser.add_argument("--cli", action="store_true", help="Rodar sem interface gráfica (somente terminal)")
    parser.add_argument(
        "--profile",
        choices=list(PROFILES.keys()),
        default="fast",
        help="Perfil inicial: fast (Roslit/Clams) ou general (Geral/Hard)",
    )
    parser.add_argument("--monitor", type=int, default=1, help="Índice do monitor (padrão: 1)")
    args = parser.parse_args()

    selected_monitor = max(1, args.monitor)
    init_log()
    apply_profile(args.profile)

    with mss.MSS() as sct:
        monitor_count = max(1, len(sct.monitors) - 1)

    listener = keyboard.Listener(on_press=on_press)
    listener.start()

    if args.cli or not HAS_TK:
        log("=== Fisch Macro (CLI) ===")
        macro_loop()
    else:
        log("=== Fisch Macro (GUI) ===")
        worker = threading.Thread(target=macro_loop, daemon=True)
        worker.start()
        gui = FischMacroGUI(args.profile, monitor_count)
        gui.run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        stop_macro()
        print("\n[MACRO] Encerrado pelo usuário.")
