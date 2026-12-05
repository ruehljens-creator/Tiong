import socket, subprocess, sys, urllib.request
import pytest
from tiong import netguard


@pytest.fixture(autouse=True)
def guard():
    netguard.install(); netguard.clear_violations()
    yield
    netguard.uninstall()


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "localhost", None, "127.8.9.1"])
def test_lokal_erlaubt(host):
    assert netguard.is_local(host)


@pytest.mark.parametrize("host", ["8.8.8.8", "192.168.1.5", "10.0.0.1", "huggingface.co", "0.0.0.0", "2001:db8::1", "169.254.1.1"])
def test_nicht_lokal(host):
    assert not netguard.is_local(host)


def test_connect_nach_aussen_wird_blockiert_und_gemeldet():
    s = socket.socket()
    with pytest.raises(netguard.NetworkBlocked):
        s.connect(("192.0.2.1", 443))
    s.close()
    assert netguard.violations()[-1]["target"] == "192.0.2.1"


def test_udp_und_dns_werden_blockiert():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    with pytest.raises(netguard.NetworkBlocked):
        s.sendto(b"x", ("192.0.2.1", 53))
    s.close()
    with pytest.raises(netguard.NetworkBlocked):
        socket.getaddrinfo("huggingface.co", 443)
    assert [v["kind"] for v in netguard.violations()] == ["sendto", "DNS"]


def test_urllib_kommt_nicht_raus():
    with pytest.raises(Exception):
        urllib.request.urlopen("https://huggingface.co/api/models", timeout=3)
    assert netguard.violations()


def test_loopback_funktioniert_weiter():
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
    c = socket.create_connection(("127.0.0.1", srv.getsockname()[1]), timeout=2)
    c.close(); srv.close()
    assert not netguard.violations()


def test_offline_schalter_gesetzt():
    import os
    assert os.environ["HF_HUB_OFFLINE"] == "1" and "HTTPS_PROXY" not in os.environ


def test_kindprozess_in_sandbox_hat_kein_netz():
    """Der Sandbox-Vorsatz für whisper.cpp trennt ein Kindprozess wirklich vom Netz – auch von localhost."""
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
    code = f"import socket; socket.create_connection(('127.0.0.1', {port}), timeout=2)"
    frei = subprocess.run([sys.executable, "-c", code], capture_output=True)
    gesperrt = subprocess.run(netguard.sandbox_prefix() + [sys.executable, "-c", code], capture_output=True)
    srv.close()
    assert frei.returncode == 0 and gesperrt.returncode != 0
