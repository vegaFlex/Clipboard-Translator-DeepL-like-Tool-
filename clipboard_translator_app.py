import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import keyboard
import pyperclip
from deep_translator import GoogleTranslator
from PIL import Image, ImageDraw
import pystray


class ClipboardTranslatorApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Clipboard Translator")
        self.root.geometry("760x520")
        self.root.minsize(680, 460)
        self.root.attributes("-topmost", True)

        self.last_c_press_time = 0.0
        self.double_press_window = 0.55
        self.running = False
        self.hotkey_registered = False
        self.last_translated_text = ""
        self.last_clipboard_text = ""
        self.tray_icon = None
        self.tray_thread = None

        self.source_lang = tk.StringVar(value="auto")
        self.target_lang = tk.StringVar(value="bg")
        self.status_var = tk.StringVar(value="Готово")
        self.auto_clear_var = tk.BooleanVar(value=False)
        self.minimize_after_copy_var = tk.BooleanVar(value=False)
        self.start_hidden_var = tk.BooleanVar(value=False)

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

        self.reverse_languages = {v: k for k, v in self.languages.items()}

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.start_listening()
        self._setup_tray()

    def _build_ui(self):
        self.root.configure(padx=14, pady=14)

        top_frame = ttk.Frame(self.root)
        top_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(top_frame, text="Source").grid(row=0, column=0, padx=(0, 8), sticky="w")
        self.source_combo = ttk.Combobox(
            top_frame,
            values=list(self.languages.keys()),
            state="readonly",
            width=16,
        )
        self.source_combo.set("Auto")
        self.source_combo.grid(row=0, column=1, padx=(0, 16), sticky="w")
        self.source_combo.bind("<<ComboboxSelected>>", self._on_source_change)

        ttk.Label(top_frame, text="Target").grid(row=0, column=2, padx=(0, 8), sticky="w")
        self.target_combo = ttk.Combobox(
            top_frame,
            values=[k for k in self.languages.keys() if k != "Auto"],
            state="readonly",
            width=16,
        )
        self.target_combo.set("Bulgarian")
        self.target_combo.grid(row=0, column=3, padx=(0, 16), sticky="w")
        self.target_combo.bind("<<ComboboxSelected>>", self._on_target_change)

        self.start_btn = ttk.Button(top_frame, text="Старт", command=self.start_listening)
        self.start_btn.grid(row=0, column=4, padx=(0, 8))

        self.stop_btn = ttk.Button(top_frame, text="Стоп", command=self.stop_listening)
        self.stop_btn.grid(row=0, column=5, padx=(0, 8))

        self.translate_btn = ttk.Button(top_frame, text="Преведи сега", command=self.translate_clipboard_now)
        self.translate_btn.grid(row=0, column=6)

        options_frame = ttk.Frame(self.root)
        options_frame.pack(fill="x", pady=(0, 10))

        ttk.Checkbutton(
            options_frame,
            text="Изчисти полетата преди нов превод",
            variable=self.auto_clear_var,
        ).pack(side="left", padx=(0, 18))

        ttk.Checkbutton(
            options_frame,
            text="Минимизирай след копиране на превода",
            variable=self.minimize_after_copy_var,
        ).pack(side="left", padx=(0, 18))

        ttk.Checkbutton(
            options_frame,
            text="Стартирай скрито в tray",
            variable=self.start_hidden_var,
        ).pack(side="left")

        info_frame = ttk.Frame(self.root)
        info_frame.pack(fill="x", pady=(0, 10))

        info_text = (
            "Начин на работа: маркираш текст, натискаш Ctrl + C два пъти бързо, "
            "програмата взима clipboard текста и го превежда автоматично. При затваряне не спира, а се скрива долу до часовника."
        )
        ttk.Label(info_frame, text=info_text, wraplength=720, justify="left").pack(anchor="w")

        editors_frame = ttk.Frame(self.root)
        editors_frame.pack(fill="both", expand=True)
        editors_frame.columnconfigure(0, weight=1)
        editors_frame.columnconfigure(1, weight=1)
        editors_frame.rowconfigure(1, weight=1)

        ttk.Label(editors_frame, text="Оригинален текст").grid(row=0, column=0, sticky="w", pady=(0, 6))
        ttk.Label(editors_frame, text="Превод").grid(row=0, column=1, sticky="w", pady=(0, 6), padx=(12, 0))

        self.input_text = tk.Text(editors_frame, wrap="word", font=("Segoe UI", 11), height=14)
        self.input_text.grid(row=1, column=0, sticky="nsew")

        self.output_text = tk.Text(editors_frame, wrap="word", font=("Segoe UI", 11), height=14)
        self.output_text.grid(row=1, column=1, sticky="nsew", padx=(12, 0))

        buttons_frame = ttk.Frame(self.root)
        buttons_frame.pack(fill="x", pady=(10, 0))

        ttk.Button(buttons_frame, text="Копирай превода", command=self.copy_translation).pack(side="left", padx=(0, 8))
        ttk.Button(buttons_frame, text="Размени езици", command=self.swap_languages).pack(side="left", padx=(0, 8))
        ttk.Button(buttons_frame, text="Изчисти", command=self.clear_texts).pack(side="left")

        status_bar = ttk.Label(self.root, textvariable=self.status_var, anchor="w")
        status_bar.pack(fill="x", pady=(12, 0))

    def _on_source_change(self, _event=None):
        selected = self.source_combo.get()
        self.source_lang.set(self.languages[selected])

    def _on_target_change(self, _event=None):
        selected = self.target_combo.get()
        self.target_lang.set(self.languages[selected])

    def set_status(self, text: str):
        self.root.after(0, lambda: self.status_var.set(text))

    def start_listening(self):
        if self.hotkey_registered:
            self.running = True
            self.set_status("Слушането вече е активно")
            return

        try:
            keyboard.on_press_key("c", self._handle_c_press, suppress=False)
            self.running = True
            self.hotkey_registered = True
            self.set_status("Слушането е включено. Натисни Ctrl + C два пъти бързо")
        except Exception as exc:
            messagebox.showerror("Грешка", f"Не успях да стартирам слушането.\n\n{exc}")
            self.set_status("Грешка при стартиране")

    def stop_listening(self):
        self.running = False
        self.set_status("Слушането е спряно")

    def _handle_c_press(self, event):
        if not self.running:
            return

        if not keyboard.is_pressed("ctrl"):
            return

        now = time.time()
        if now - self.last_c_press_time <= self.double_press_window:
            self.last_c_press_time = 0.0
            threading.Thread(target=self._delayed_translate_from_clipboard, daemon=True).start()
        else:
            self.last_c_press_time = now

    def _delayed_translate_from_clipboard(self):
        time.sleep(0.15)
        self.translate_clipboard_now()

    def translate_clipboard_now(self):
        threading.Thread(target=self._translate_clipboard_worker, daemon=True).start()

    def _translate_clipboard_worker(self):
        try:
            text = pyperclip.paste().strip()
            if not text:
                self.set_status("Clipboard е празен")
                return

            if text == self.last_clipboard_text and text == self.last_translated_text:
                self.set_status("Същият текст вече е преведен")
                return

            if self.auto_clear_var.get():
                self.root.after(0, self.clear_texts)

            self.last_clipboard_text = text
            self.set_status("Превеждам...")

            translated = GoogleTranslator(
                source=self.source_lang.get(),
                target=self.target_lang.get(),
            ).translate(text)

            self.last_translated_text = translated
            self.root.after(0, lambda: self._show_translation(text, translated))
            self.set_status("Преводът е готов")
        except Exception as exc:
            self.set_status("Грешка при превод")
            self.root.after(0, lambda: messagebox.showerror("Грешка", f"Проблем при превод:\n\n{exc}"))

    def _show_translation(self, original: str, translated: str):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

        self.input_text.delete("1.0", "end")
        self.input_text.insert("1.0", original)

        self.output_text.delete("1.0", "end")
        self.output_text.insert("1.0", translated)

    def copy_translation(self):
        translated = self.output_text.get("1.0", "end").strip()
        if not translated:
            self.set_status("Няма превод за копиране")
            return

        pyperclip.copy(translated)
        self.set_status("Преводът е копиран")

        if self.minimize_after_copy_var.get():
            self.root.iconify()

    def clear_texts(self):
        self.input_text.delete("1.0", "end")
        self.output_text.delete("1.0", "end")
        self.set_status("Полетата са изчистени")

    def swap_languages(self):
        current_source = self.source_lang.get()
        current_target = self.target_lang.get()

        if current_source == "auto":
            current_source = "en"

        self.source_lang.set(current_target)
        self.target_lang.set(current_source)

        self.source_combo.set(self.reverse_languages.get(current_target, "English"))
        self.target_combo.set(self.reverse_languages.get(current_source, "English"))
        self.set_status("Езиците са разменени")

    def _create_tray_image(self):
        image = Image.new("RGBA", (64, 64), (255, 255, 255, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((6, 6, 58, 58), radius=12, fill=(38, 99, 235, 255))
        draw.text((18, 16), "T", fill=(255, 255, 255, 255))
        return image

    def _setup_tray(self):
        if self.tray_icon is not None:
            return

        menu = pystray.Menu(
            pystray.MenuItem("Покажи", self._tray_show_window),
            pystray.MenuItem("Скрий", self._tray_hide_window),
            pystray.MenuItem("Старт на слушането", self._tray_start_listening),
            pystray.MenuItem("Стоп на слушането", self._tray_stop_listening),
            pystray.MenuItem("Изход", self._tray_exit_app),
        )
        self.tray_icon = pystray.Icon("clipboard_translator", self._create_tray_image(), "Clipboard Translator", menu)
        self.tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
        self.tray_thread.start()

    def _tray_show_window(self, icon=None, item=None):
        self.root.after(0, self.show_from_tray)

    def _tray_hide_window(self, icon=None, item=None):
        self.root.after(0, self.hide_to_tray)

    def _tray_start_listening(self, icon=None, item=None):
        self.root.after(0, self.start_listening)

    def _tray_stop_listening(self, icon=None, item=None):
        self.root.after(0, self.stop_listening)

    def _tray_exit_app(self, icon=None, item=None):
        self.root.after(0, self.on_close)

    def hide_to_tray(self):
        self.root.withdraw()
        self.set_status("Програмата е скрита в tray и продължава да работи")

    def show_from_tray(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.set_status("Програмата е показана")

    def on_close(self):
        try:
            keyboard.unhook_all()
        except Exception:
            pass

        try:
            if self.tray_icon is not None:
                self.tray_icon.stop()
        except Exception:
            pass

        self.root.destroy()

    def run(self):
        if self.start_hidden_var.get():
            self.hide_to_tray()
        self.root.mainloop()


if __name__ == "__main__":
    app = ClipboardTranslatorApp()
    app.run()
