"""Naming convention for the files of a job: every one starts with the job id.

``<job_id>.<ext>`` is the main file of its kind; when several share the extension
a suffix tells them apart: ``<job_id>-<suffix>.<ext>``. Listing ``*<job_id>*``
therefore finds everything a job stored or generated.
"""
import re


def safe_part(value: str, fallback: str = "") -> str:
    """Keep only filename-safe characters (ids and suffixes may come from the client)."""
    return re.sub(r"[^A-Za-z0-9_-]", "", value or "") or fallback


def job_file_name(job_id: str, extension: str, suffix: str = "") -> str:
    base = safe_part(job_id, "job")
    suffix = safe_part(suffix)
    return f"{base}-{suffix}.{extension.lstrip('.')}" if suffix else f"{base}.{extension.lstrip('.')}"
