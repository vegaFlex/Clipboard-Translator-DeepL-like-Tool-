# Clipboard Translator (DeepL-like Tool)

Desktop Python application that translates selected text instantly using double Ctrl+C.

## Features
- Double Ctrl+C to translate selected text
- Automatic clipboard detection
- Background tray mode (runs even when window is closed)
- GUI with original and translated text
- Copy translation button
- Language selection (auto → target)

## Tech Stack
- Python
- Tkinter
- keyboard
- pyperclip
- deep-translator
- pystray
- pillow

## How to Run
pip install -r requirements.txt  
python clipboard_translator_app.py  

## How to Use
1. Start the app  
2. Select text anywhere  
3. Press Ctrl+C twice  
4. Translation appears instantly  

## Build EXE
pip install pyinstaller  
pyinstaller --noconsole --onefile clipboard_translator_app.py  

## Use Case
Simulates a real desktop automation tool similar to DeepL Desktop, focused on productivity and fast translation workflows.