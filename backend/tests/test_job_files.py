"""Convención de nombres: todo fichero de un trabajo empieza por su job id."""
import pytest

from backend.src.domain.job_files import job_file_name

JOB_ID = "6866f1f6-3761-4a72-aa37-6646d46774f8"


def test_main_file_of_a_kind_is_the_job_id_plus_extension():
    assert job_file_name(JOB_ID, "txt") == f"{JOB_ID}.txt"


def test_a_suffix_distinguishes_files_with_the_same_extension():
    assert job_file_name(JOB_ID, "md", "resumen") == f"{JOB_ID}-resumen.md"


def test_extension_dot_is_accepted():
    assert job_file_name(JOB_ID, ".json", "tecnico") == f"{JOB_ID}-tecnico.json"


@pytest.mark.parametrize("job_id", ["../../etc/passwd", "a/b", "x\ny"])
def test_unsafe_characters_never_reach_the_file_name(job_id):
    name = job_file_name(job_id, "txt", "../x")
    assert "/" not in name and ".." not in name and "\n" not in name


def test_empty_job_id_still_gives_a_valid_name():
    assert job_file_name("", "txt") == "job.txt"
