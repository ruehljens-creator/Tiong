import sys, pathlib, wave
import numpy as np, pytest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from tiong import wavio
from tiong.config import Config
from mock_pt import MockProTools
from tiong.engines.fake import FakeConverter, FakeRecognizer, FakeSynthesizer

TOKEN, MCP_TOKEN = "app-token-fuer-tests-0001", "mcp-token-fuer-tests-0002"


@pytest.fixture
def cfg(tmp_path):
    c = Config(support_dir=tmp_path / "support", temp_dir=tmp_path / "jobs", log_dir=tmp_path / "logs")
    c.voices_dir.mkdir(parents=True)
    t = np.arange(24000 * 3) / 24000
    wavio.write(c.voices_dir / "anna.wav", 0.2 * np.sin(2 * np.pi * 180 * t), 24000, "PCM_16")
    (c.voices_dir / "anna.json").write_text('{"name": "Anna", "gender": "w"}', encoding="utf-8")
    return c


@pytest.fixture
def rig(cfg):
    from fastapi.testclient import TestClient
    from tiong.api import create_app
    pt, vc, asr, tts = MockProTools(), FakeConverter(), FakeRecognizer(), FakeSynthesizer()
    app = create_app(cfg, pt, vc, asr, tts, token=TOKEN, mcp_token=MCP_TOKEN, extra_hosts=("testserver",))
    client = TestClient(app, headers={"X-Tiong-Token": TOKEN})
    class Rig: pass
    r = Rig(); r.cfg, r.pt, r.vc, r.asr, r.tts, r.app, r.client, r.jobs = cfg, pt, vc, asr, tts, app, client, app.state.jobs
    return r
