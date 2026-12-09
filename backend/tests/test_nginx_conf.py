"""nginx.conf guards for the upload path (static checks on the config text)."""
import re
from pathlib import Path

CONF = (Path(__file__).resolve().parents[2] / "nginx.conf").read_text()


def block(location):
    m = re.search(r"location\s+=?\s*" + re.escape(location) + r"\s*\{(.*?)\n    \}", CONF, re.S)
    assert m, f"missing location {location}"
    return m.group(1)


def test_global_body_limit_is_small_and_only_upload_routes_allow_more():
    assert re.search(r"^\s*client_max_body_size 1M;", CONF, re.M)
    assert "client_max_body_size 10M;" in block("/api/upload-chunk")
    assert "client_max_body_size 500M;" in block("/api/process-audio")


def test_upload_routes_stream_the_body_to_the_backend():
    for loc in ("/api/upload-chunk", "/api/process-audio"):
        assert "proxy_request_buffering off;" in block(loc)


def test_backend_is_reached_through_a_keepalive_upstream():
    up = re.search(r"upstream backend \{(.*?)\}", CONF, re.S).group(1)
    assert "keepalive" in up
    assert "proxy_pass http://backend;" in block("/api/")
    assert 'proxy_set_header Connection "";' in block("/api/")
