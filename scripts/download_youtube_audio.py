#!/usr/bin/env python3
"""Descarga el audio de un vídeo de YouTube (solo para pruebas).

Uso:
    venv_transcriber/bin/python scripts/download_youtube_audio.py "https://youtu.be/XXXXXXXXXXX"
    venv_transcriber/bin/python scripts/download_youtube_audio.py URL -o /tmp/pruebas -f wav

Requiere yt-dlp (en el venv) y ffmpeg en el PATH. Por defecto guarda un MP3 en
scripts/downloads/ y muestra la ruta del archivo.
"""
import argparse
import sys
from pathlib import Path

import yt_dlp

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "downloads"
FORMATS = ("mp3", "m4a", "wav", "opus")


def download_audio(url: str, output_dir: Path, audio_format: str = "mp3") -> Path:
    """Descarga el mejor audio disponible, lo convierte a ``audio_format`` y devuelve la ruta."""
    output_dir.mkdir(parents=True, exist_ok=True)
    options = {
        "format": "bestaudio/best",
        "outtmpl": str(output_dir / "%(title).150B [%(id)s].%(ext)s"),
        "noplaylist": True,  # un enlace compartido puede traer &list=...: solo el vídeo
        "restrictfilenames": False,
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": audio_format}],
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
        original = Path(ydl.prepare_filename(info))
    return original.with_suffix(f".{audio_format}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Descarga el audio de un vídeo de YouTube.")
    parser.add_argument("url", help="enlace del vídeo (también vale el enlace compartido youtu.be/...)")
    parser.add_argument("-o", "--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR,
                        help=f"carpeta de destino (por defecto: {DEFAULT_OUTPUT_DIR})")
    parser.add_argument("-f", "--format", choices=FORMATS, default="mp3", help="formato de audio (por defecto: mp3)")
    args = parser.parse_args(argv)

    try:
        path = download_audio(args.url, args.output_dir, args.format)
    except yt_dlp.utils.DownloadError as exc:
        print(f"Error al descargar: {exc}", file=sys.stderr)
        return 1
    print(f"Audio guardado en: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
