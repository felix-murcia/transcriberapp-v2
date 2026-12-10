"""Turns a transcript exported by a meeting tool (VTT/SRT) into plain "Name: text" turns."""
import re
from dataclasses import dataclass, field

_CUE_TIME = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->\s*\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}")
_VOICE_TAG = re.compile(r"^<v(?:\.[^\s>]+)?\s+([^>]+)>(.*?)(?:</v>)?$")
_ANY_TAG = re.compile(r"</?[^>]+>")
_INLINE_SPEAKER = re.compile(r"^([^:\d][^:]{0,59}):\s+(\S.*)$")
_CUE_NUMBER = re.compile(r"^\d+$")


@dataclass
class ParsedTranscript:
    text: str
    speakers: list[str] = field(default_factory=list)


def _split_speaker(line: str) -> tuple[str | None, str]:
    voice = _VOICE_TAG.match(line)
    if voice:
        return voice.group(1).strip(), _ANY_TAG.sub("", voice.group(2)).strip()
    clean = _ANY_TAG.sub("", line).strip()
    inline = _INLINE_SPEAKER.match(clean)
    if inline:
        return inline.group(1).strip(), inline.group(2).strip()
    return None, clean


def parse_transcript(content: str, filename: str = "") -> ParsedTranscript:
    lines = content.replace("\r\n", "\n").split("\n")
    if not any(_CUE_TIME.match(line.strip()) for line in lines):
        is_empty_vtt = content.lstrip().startswith("WEBVTT")
        return ParsedTranscript(text="" if is_empty_vtt else content.strip())

    turns: list[tuple[str | None, str]] = []
    in_cue = False
    for raw in lines:
        line = raw.strip()
        if _CUE_TIME.match(line):
            in_cue = True
            continue
        if not line:
            in_cue = False
            continue
        if not in_cue:
            continue  # WEBVTT header, cue numbers, NOTE blocks
        speaker, text = _split_speaker(line)
        if not text:
            continue
        if turns and (speaker is None or speaker == turns[-1][0]):
            turns[-1] = (turns[-1][0], f"{turns[-1][1]} {text}")
        else:
            turns.append((speaker, text))

    speakers: list[str] = []
    for name, _ in turns:
        if name and name not in speakers:
            speakers.append(name)
    text = "\n".join(f"{name}: {body}" if name else body for name, body in turns)
    return ParsedTranscript(text=text, speakers=speakers)
