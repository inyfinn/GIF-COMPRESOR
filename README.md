# GIF Compressor

Narzędzie do kompresji GIF-ów marketingowych — tryb web (Flask) + skrypty CLI.

Repozytorium: [github.com/inyfinn/GIF-COMPRESOR](https://github.com/inyfinn/GIF-COMPRESOR)

## Uruchomienie

```bat
URUCHOM.bat
```

Otwiera http://localhost:5050

## Tryby kompresji

| Tryb | Folder wyjściowy | Opis |
|------|------------------|------|
| **Jakość** (1–10) | `Skompresowane/` | Kolory + lossy, 2 z 3 klatek. Poziom 6 = zalecany. |
| **Klatki** (1–10) | `Skompresowane/` | Tylko redukcja klatek, bez zmiany jakości. |
| **ULTRA** | `Skompresowane ULTRA/` | Max 4 klatki (zamrożone + ostatnia), lossy 70. Timing oryginalny. |

## CLI

```bash
cd gif-app
python compress_quality.py -i "folder" -l 6
python compress_frames.py -i "folder" -l 6
python compress_ultra.py -i "folder" --clean
python run_all.py
```

## Wymagania

- Python 3.10+
- `pip install -r requirements.txt`
- gifsicle (pobierany automatycznie przy pierwszym uruchomieniu)
