from __future__ import annotations

import json
import queue
import sys
import threading
import time
import tkinter as tk
from ctypes import windll
from pathlib import Path
from tkinter import messagebox, ttk

import keyboard
import pyperclip
import pystray
from deep_translator import GoogleTranslator
from PIL import Image, ImageDraw, ImageFont

APP_TITLE = "Clipboard Translator"
APP_ID = "vega.clipboardtranslator.desktop"
SETTINGS_FILE = "app_settings.json"
DEFAULT_SETTINGS = {
    "source_lang": "auto",
    "target_lang": "bg",
    "auto_clear": False,
    "minimize_after_copy": False,
    "start_hidden": False,
    "always_on_top": True,
}


class ClipboardTranslatorApp:
    def __init__(self) -> None:
        self.runtime_dir = self._get_runtime_dir()
        self.app_dir = self._get_app_dir()
        self.settings_path = self.app_dir / SETTINGS_FILE
        self.settings = self._load_settings()
        self.icon_path = self.runtime_dir / "assets" / "app_icon.ico"
        self.tray_image_path = self.runtime_dir / "assets" / "app_icon.png"

        self.root = tk.Tk()
        self._apply_windows_app_id()
        self.root.title(APP_TITLE)
        self.root.geometry("980x700")
        self.root.minsize(860, 580)

        self.ui_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.keyboard_hook = None
        self.tray_icon = None
        self.tray_thread = None
        self.running = False
        self.translation_in_progress = False
        self.last_c_press_time = 0.0
        self.double_press_window = 0.55
        self.last_request_signature: tuple[str, str, str] | None = None

        self.languages = {
            "Auto": "auto",
            "Bulgarian": "bg",
            "English": "en",
            "German": "de",
            "French": "fr",
            "Spanish": "es",
            "Italian": "it",
            "Romanian": "ro",
            "Turkish": "tr",
            "Russian": "ru",
            "Greek": "el",
        }
        self.reverse_languages = {value: key for key, value in self.languages.items()}

        self.source_lang = tk.StringVar(value=self.settings["source_lang"])
        self.target_lang = tk.StringVar(value=self.settings["target_lang"])
        self.status_var = tk.StringVar(value="Готово")
        self.auto_clear_var = tk.BooleanVar(value=self.settings["auto_clear"])
        self.minimize_after_copy_var = tk.BooleanVar(value=self.settings["minimize_after_copy"])
        self.start_hidden_var = tk.BooleanVar(value=self.settings["start_hidden"])
        self.always_on_top_var = tk.BooleanVar(value=self.settings["always_on_top"])

        self._configure_style()
        self._apply_app_icon()
        self._build_ui()
        self._bind_setting_traces()
        self._apply_window_flags()

        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self._setup_tray()
        self.root.after(80, self._process_ui_queue)
        self.start_listening()

    def _get_runtime_dir(self) -> Path:
        if getattr(sys, "frozen", False):
            return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        return Path(__file__).resolve().parent

    def _get_app_dir(self) -> Path:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent
        return Path(__file__).resolve().parent

    def _load_settings(self) -> dict[str, object]:
        settings = DEFAULT_SETTINGS.copy()
        if not self.settings_path.exists():
            return settings

        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return settings

        for key, default_value in DEFAULT_SETTINGS.items():
            value = raw.get(key, default_value)
            if isinstance(default_value, bool):
                settings[key] = bool(value)
            else:
                settings[key] = value
        return settings

    def _save_settings(self) -> None:
        payload = {
            "source_lang": self.source_lang.get(),
            "target_lang": self.target_lang.get(),
            "auto_clear": self.auto_clear_var.get(),
            "minimize_after_copy": self.minimize_after_copy_var.get(),
            "start_hidden": self.start_hidden_var.get(),
            "always_on_top": self.always_on_top_var.get(),
        }
        try:
            self.settings_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            self.status_var.set("Не успях да запазя настройките")

    def _bind_setting_traces(self) -> None:
        for variable in (
            self.source_lang,
            self.target_lang,
            self.auto_clear_var,
            self.minimize_after_copy_var,
            self.start_hidden_var,
            self.always_on_top_var,
        ):
            variable.trace_add("write", self._on_setting_changed)

    def _on_setting_changed(self, *_args) -> None:
        self._apply_window_flags()
        self._save_settings()

    def _apply_app_icon(self) -> None:
        if self.tray_image_path.exists():
            try:
                self.window_icon = tk.PhotoImage(file=str(self.tray_image_path))
                self.root.iconphoto(True, self.window_icon)
            except Exception:
                self.window_icon = None
        else:
            self.window_icon = None

        if self.icon_path.exists():
            try:
                self.root.iconbitmap(default=str(self.icon_path))
            except Exception:
                pass

    def _apply_windows_app_id(self) -> None:
        if sys.platform != "win32":
            return
        try:
            windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        self.root.configure(bg="#e8eef5")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("Toolbar.TFrame", background="#f7fafd")
        style.configure("HeroPanel.TFrame", background="#163a63")
        style.configure("Muted.TLabel", background="#ffffff", foreground="#5f6f82", font=("Segoe UI", 10))
        style.configure("ToolbarLabel.TLabel", background="#f7fafd", foreground="#334155", font=("Segoe UI Semibold", 9))
        style.configure("Hero.TLabel", background="#163a63", foreground="#ffffff", font=("Segoe UI Semibold", 23))
        style.configure("HeroSub.TLabel", background="#163a63", foreground="#d4e4f7", font=("Segoe UI", 10))
        style.configure("StatusValue.TLabel", background="#163a63", foreground="#ffffff", font=("Segoe UI Semibold", 10))
        style.configure("Pill.TLabel", background="#dbeafe", foreground="#12304f", font=("Segoe UI Semibold", 9))
        style.configure("SectionTitle.TLabel", background="#ffffff", foreground="#12304f", font=("Segoe UI Semibold", 11))
        style.configure("Section.TLabelframe", background="#ffffff", borderwidth=1, relief="solid")
        style.configure("Section.TLabelframe.Label", background="#ffffff", foreground="#12304f", font=("Segoe UI Semibold", 10))
        style.configure(
            "Primary.TButton",
            font=("Segoe UI Semibold", 10),
            padding=(16, 10),
            background="#1d4ed8",
            foreground="#ffffff",
            borderwidth=0,
        )
        style.map("Primary.TButton", background=[("active", "#1e40af")])
        style.configure(
            "Secondary.TButton",
            font=("Segoe UI", 10),
            padding=(14, 10),
            background="#eef4fb",
            foreground="#16324f",
            borderwidth=0,
        )
        style.map("Secondary.TButton", background=[("active", "#dbe8f6")])
        style.configure("App.TCheckbutton", background="#ffffff", foreground="#223447", font=("Segoe UI", 10))
        style.map("App.TCheckbutton", background=[("active", "#ffffff")])
        style.configure(
            "App.TCombobox",
            padding=6,
            fieldbackground="#ffffff",
            background="#ffffff",
            foreground="#10243e",
            arrowsize=15,
        )

    def _build_ui(self) -> None:
        shell = ttk.Frame(self.root, padding=18, style="Card.TFrame")
        shell.pack(fill="both", expand=True, padx=18, pady=18)

        header = ttk.Frame(shell, padding=18, style="HeroPanel.TFrame")
        header.pack(fill="x", pady=(0, 14))
        header.columnconfigure(0, weight=1)
        header.columnconfigure(1, weight=0)

        header_left = ttk.Frame(header, style="HeroPanel.TFrame")
        header_left.grid(row=0, column=0, sticky="w")
        ttk.Label(header_left, text="Clipboard Translator", style="Hero.TLabel").pack(anchor="w")
        ttk.Label(
            header_left,
            text="Маркираш текст, натискаш Ctrl + C два пъти и приложението превежда clipboard съдържанието безопасно във фонов режим.",
            style="HeroSub.TLabel",
            wraplength=640,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

        header_right = ttk.Frame(header, style="HeroPanel.TFrame")
        header_right.grid(row=0, column=1, sticky="e")
        ttk.Label(header_right, text="Състояние", style="HeroSub.TLabel").pack(anchor="e")
        ttk.Label(header_right, textvariable=self.status_var, style="StatusValue.TLabel").pack(anchor="e", pady=(2, 0))

        controls = ttk.Frame(shell, padding=14, style="Toolbar.TFrame")
        controls.pack(fill="x", pady=(0, 14))
        for column in range(4):
            controls.columnconfigure(column, weight=0)
        controls.columnconfigure(4, weight=1)

        ttk.Label(controls, text="SOURCE", style="ToolbarLabel.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.source_combo = ttk.Combobox(
            controls,
            values=list(self.languages.keys()),
            textvariable=tk.StringVar(value=self.reverse_languages.get(self.source_lang.get(), "Auto")),
            state="readonly",
            width=16,
            style="App.TCombobox",
        )
        self.source_combo.grid(row=0, column=1, sticky="w", padx=(0, 20))
        self.source_combo.bind("<<ComboboxSelected>>", self._on_source_change)
        self.source_combo.set(self.reverse_languages.get(self.source_lang.get(), "Auto"))

        ttk.Label(controls, text="TARGET", style="ToolbarLabel.TLabel").grid(row=0, column=2, sticky="w", padx=(0, 8))
        self.target_combo = ttk.Combobox(
            controls,
            values=[name for name in self.languages if name != "Auto"],
            state="readonly",
            width=16,
            style="App.TCombobox",
        )
        self.target_combo.grid(row=0, column=3, sticky="w", padx=(0, 12))
        self.target_combo.bind("<<ComboboxSelected>>", self._on_target_change)
        self.target_combo.set(self.reverse_languages.get(self.target_lang.get(), "Bulgarian"))

        actions = ttk.Frame(controls, style="Toolbar.TFrame")
        actions.grid(row=0, column=4, sticky="e")
        self.start_btn = ttk.Button(actions, text="Старт", style="Primary.TButton", command=self.start_listening, width=10)
        self.start_btn.pack(side="left", padx=(0, 8))
        self.stop_btn = ttk.Button(actions, text="Стоп", style="Secondary.TButton", command=self.stop_listening, width=10)
        self.stop_btn.pack(side="left", padx=(0, 8))
        self.translate_btn = ttk.Button(actions, text="Преведи сега", style="Secondary.TButton", command=self.translate_clipboard_now, width=14)
        self.translate_btn.pack(side="left")

        summary = ttk.Frame(shell, style="Card.TFrame")
        summary.pack(fill="x", pady=(0, 12))
        ttk.Label(summary, text="DOUBLE CTRL+C", style="Pill.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary, text="AUTO DETECT", style="Pill.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(summary, text="TRAY READY", style="Pill.TLabel").pack(side="left")

        options = ttk.LabelFrame(shell, text="Настройки", padding=14, style="Section.TLabelframe")
        options.pack(fill="x", pady=(0, 12))
        options.columnconfigure(0, weight=1)
        options.columnconfigure(1, weight=1)

        ttk.Checkbutton(options, text="Изчисти полетата преди нов превод", variable=self.auto_clear_var, style="App.TCheckbutton").grid(row=0, column=0, sticky="w", padx=(0, 18), pady=(0, 8))
        ttk.Checkbutton(options, text="Скрий в tray след копиране на превода", variable=self.minimize_after_copy_var, style="App.TCheckbutton").grid(row=0, column=1, sticky="w", padx=(0, 18), pady=(0, 8))
        ttk.Checkbutton(options, text="Стартирай скрито в tray", variable=self.start_hidden_var, style="App.TCheckbutton").grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(options, text="Винаги най-отгоре", variable=self.always_on_top_var, style="App.TCheckbutton").grid(row=1, column=1, sticky="w")

        status_hint = ttk.Frame(shell, padding=12, style="Toolbar.TFrame")
        status_hint.pack(fill="x", pady=(0, 12))
        ttk.Label(status_hint, text="Бърз workflow", style="SectionTitle.TLabel").pack(anchor="w")
        ttk.Label(
            status_hint,
            text="1. Копираш текст от което и да е приложение. 2. Натискаш Ctrl + C два пъти. 3. Преводът излиза тук и може веднага да се копира обратно.",
            style="Muted.TLabel",
            wraplength=840,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

        editors = ttk.Panedwindow(shell, orient="horizontal")
        editors.pack(fill="both", expand=True)

        left_card = ttk.LabelFrame(editors, text="Оригинален текст", padding=10, style="Section.TLabelframe")
        right_card = ttk.LabelFrame(editors, text="Превод", padding=10, style="Section.TLabelframe")
        editors.add(left_card, weight=1)
        editors.add(right_card, weight=1)

        self.input_text = tk.Text(
            left_card,
            wrap="word",
            font=("Segoe UI", 11),
            height=16,
            padx=12,
            pady=12,
            bd=0,
            relief="flat",
            background="#f8fafc",
            foreground="#1f2937",
            insertbackground="#1f2937",
            highlightthickness=1,
            highlightbackground="#d7e1ec",
            highlightcolor="#9db6d8",
        )
        self.input_text.pack(fill="both", expand=True)

        self.output_text = tk.Text(
            right_card,
            wrap="word",
            font=("Segoe UI", 11),
            height=16,
            padx=12,
            pady=12,
            bd=0,
            relief="flat",
            background="#eef6ff",
            foreground="#10243e",
            insertbackground="#10243e",
            highlightthickness=1,
            highlightbackground="#d7e1ec",
            highlightcolor="#9db6d8",
        )
        self.output_text.pack(fill="both", expand=True)

        footer = ttk.Frame(shell, padding=(0, 6, 0, 0), style="Card.TFrame")
        footer.pack(fill="x", pady=(12, 0))

        ttk.Button(footer, text="Копирай превода", style="Primary.TButton", command=self.copy_translation).pack(side="left", padx=(0, 8))
        ttk.Button(footer, text="Размени езици", style="Secondary.TButton", command=self.swap_languages).pack(side="left", padx=(0, 8))
        ttk.Button(footer, text="Изчисти", style="Secondary.TButton", command=self.clear_texts).pack(side="left")

    def _apply_window_flags(self) -> None:
        self.root.attributes("-topmost", self.always_on_top_var.get())

    def _set_busy(self, busy: bool) -> None:
        self.translation_in_progress = busy
        state = "disabled" if busy else "normal"
        self.translate_btn.configure(state=state)
        self.start_btn.configure(state="disabled" if busy and self.running else "normal")

    def _on_source_change(self, _event=None) -> None:
        selected = self.source_combo.get()
        self.source_lang.set(self.languages[selected])

    def _on_target_change(self, _event=None) -> None:
        selected = self.target_combo.get()
        self.target_lang.set(self.languages[selected])

    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def _enqueue_ui(self, action: str, payload: object = None) -> None:
        self.ui_queue.put((action, payload))

    def _process_ui_queue(self) -> None:
        while True:
            try:
                action, payload = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            if action == "translate_clipboard":
                self._translate_clipboard_on_main()
            elif action == "translation_done":
                original, translated = payload
                self._set_busy(False)
                self._show_translation(original, translated)
                self.set_status("Преводът е готов")
            elif action == "translation_error":
                self._set_busy(False)
                self.set_status("Грешка при превод")
                messagebox.showerror("Грешка", f"Проблем при превод:\n\n{payload}")
            elif action == "show_window":
                self.show_from_tray()
            elif action == "hide_window":
                self.hide_to_tray()
            elif action == "start_listening":
                self.start_listening()
            elif action == "stop_listening":
                self.stop_listening()
            elif action == "exit":
                self.on_close()

        self.root.after(80, self._process_ui_queue)

    def start_listening(self) -> None:
        if self.keyboard_hook is not None:
            self.running = True
            self._refresh_listening_buttons()
            self.set_status("Слушането вече е активно")
            return

        try:
            self.keyboard_hook = keyboard.on_press_key("c", self._handle_c_press, suppress=False)
            self.running = True
            self._refresh_listening_buttons()
            self.set_status("Слушането е включено. Натисни Ctrl + C два пъти бързо")
        except Exception as exc:
            self.keyboard_hook = None
            self.running = False
            self._refresh_listening_buttons()
            messagebox.showerror("Грешка", f"Не успях да стартирам слушането.\n\n{exc}")
            self.set_status("Грешка при стартиране")

    def stop_listening(self) -> None:
        if self.keyboard_hook is not None:
            try:
                keyboard.unhook(self.keyboard_hook)
            except Exception:
                pass
        self.keyboard_hook = None
        self.running = False
        self._refresh_listening_buttons()
        self.set_status("Слушането е спряно")

    def _refresh_listening_buttons(self) -> None:
        self.start_btn.configure(state="disabled" if self.running else "normal")
        self.stop_btn.configure(state="normal" if self.running else "disabled")

    def _handle_c_press(self, _event) -> None:
        if not self.running or not keyboard.is_pressed("ctrl"):
            return

        now = time.perf_counter()
        if now - self.last_c_press_time <= self.double_press_window:
            self.last_c_press_time = 0.0
            threading.Thread(target=self._queue_delayed_translation, daemon=True).start()
        else:
            self.last_c_press_time = now

    def _queue_delayed_translation(self) -> None:
        time.sleep(0.16)
        self._enqueue_ui("translate_clipboard")

    def translate_clipboard_now(self) -> None:
        self._translate_clipboard_on_main()

    def _translate_clipboard_on_main(self) -> None:
        if self.translation_in_progress:
            self.set_status("Вече има активен превод")
            return

        text = pyperclip.paste().strip()
        if not text:
            self.set_status("Clipboard е празен")
            return

        source = self.source_lang.get()
        target = self.target_lang.get()
        signature = (text, source, target)
        if signature == self.last_request_signature:
            self.set_status("Същият текст вече е преведен")
            return

        if self.auto_clear_var.get():
            self.clear_texts(update_status=False)

        self.last_request_signature = signature
        self._set_busy(True)
        self.set_status("Превеждам...")
        worker = threading.Thread(
            target=self._translate_worker,
            args=(text, source, target),
            daemon=True,
        )
        worker.start()

    def _translate_worker(self, text: str, source: str, target: str) -> None:
        try:
            translated = GoogleTranslator(source=source, target=target).translate(text)
        except Exception as exc:
            self._enqueue_ui("translation_error", str(exc))
            return

        self._enqueue_ui("translation_done", (text, translated))

    def _show_translation(self, original: str, translated: str) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

        self.input_text.delete("1.0", "end")
        self.input_text.insert("1.0", original)

        self.output_text.delete("1.0", "end")
        self.output_text.insert("1.0", translated)

    def copy_translation(self) -> None:
        translated = self.output_text.get("1.0", "end").strip()
        if not translated:
            self.set_status("Няма превод за копиране")
            return

        pyperclip.copy(translated)
        self.set_status("Преводът е копиран")

        if self.minimize_after_copy_var.get():
            self.hide_to_tray()

    def clear_texts(self, update_status: bool = True) -> None:
        self.input_text.delete("1.0", "end")
        self.output_text.delete("1.0", "end")
        self.last_request_signature = None
        if update_status:
            self.set_status("Полетата са изчистени")

    def swap_languages(self) -> None:
        current_source = self.source_lang.get()
        current_target = self.target_lang.get()

        if current_source == "auto":
            current_source = "en"

        self.source_lang.set(current_target)
        self.target_lang.set(current_source)
        self.source_combo.set(self.reverse_languages.get(current_target, "English"))
        self.target_combo.set(self.reverse_languages.get(current_source, "English"))
        self.last_request_signature = None
        self.set_status("Езиците са разменени")

    def _create_tray_image(self) -> Image.Image:
        if self.icon_path.exists():
            try:
                return Image.open(self.icon_path).convert("RGBA").resize((64, 64))
            except Exception:
                pass

        if self.tray_image_path.exists():
            try:
                return Image.open(self.tray_image_path).convert("RGBA").resize((64, 64))
            except Exception:
                pass

        image = Image.new("RGBA", (64, 64), (255, 255, 255, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((6, 6, 58, 58), radius=14, fill=(22, 101, 216, 255))
        font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), "Tr", font=font)
        x = (64 - (bbox[2] - bbox[0])) / 2
        y = (64 - (bbox[3] - bbox[1])) / 2
        draw.text((x, y), "Tr", fill=(255, 255, 255, 255), font=font)
        return image

    def _setup_tray(self) -> None:
        if self.tray_icon is not None:
            return

        menu = pystray.Menu(
            pystray.MenuItem("Покажи", self._tray_show_window),
            pystray.MenuItem("Скрий", self._tray_hide_window),
            pystray.MenuItem("Старт на слушането", self._tray_start_listening),
            pystray.MenuItem("Стоп на слушането", self._tray_stop_listening),
            pystray.MenuItem("Изход", self._tray_exit_app),
        )
        self.tray_icon = pystray.Icon("clipboard_translator", self._create_tray_image(), APP_TITLE, menu)
        self.tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
        self.tray_thread.start()

    def _tray_show_window(self, icon=None, item=None) -> None:
        self._enqueue_ui("show_window")

    def _tray_hide_window(self, icon=None, item=None) -> None:
        self._enqueue_ui("hide_window")

    def _tray_start_listening(self, icon=None, item=None) -> None:
        self._enqueue_ui("start_listening")

    def _tray_stop_listening(self, icon=None, item=None) -> None:
        self._enqueue_ui("stop_listening")

    def _tray_exit_app(self, icon=None, item=None) -> None:
        self._enqueue_ui("exit")

    def hide_to_tray(self) -> None:
        self.root.withdraw()
        self.set_status("Приложението е скрито в tray и продължава да работи")

    def show_from_tray(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.set_status("Приложението е показано")

    def on_close(self) -> None:
        self.stop_listening()
        try:
            if self.tray_icon is not None:
                self.tray_icon.stop()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        self._refresh_listening_buttons()
        if self.start_hidden_var.get():
            self.hide_to_tray()
        self.root.mainloop()


if __name__ == "__main__":
    app = ClipboardTranslatorApp()
    app.run()
