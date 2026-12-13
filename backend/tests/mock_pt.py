"""Pro-Tools-Ersatz für Tests: dieselbe Klasse wie im Betrieb, nur _run() und _version() antworten aus dem Speicher.

Die Antworten haben die Form, die Pro Tools 2026.4 im Spike geliefert hat (spikes/ptsl_spike*.py).
"""
from __future__ import annotations
import tempfile
from pathlib import Path
from typing import Callable, Optional
import numpy as np
from google.protobuf import json_format
from ptsl import PTSL_pb2 as pt
from tiong import errors, wavio
from tiong.protools import ProTools


class MockProTools(ProTools):
    def __init__(self, sample_rate=48000, bit_depth=24, channels=1, seconds=30.0, clip_start=480000):
        super().__init__()
        self.sample_rate, self.bit_depth, self.reachable, self.session_open = sample_rate, bit_depth, True, True
        self.session_name, self.version = "Mock", 2026
        self.root = Path(tempfile.mkdtemp(prefix="tiong-mock-"))     # Ordner, in dem die Sessions liegen
        self.bodies: list = []
        n = int(seconds * sample_rate)
        t = np.arange(n) / sample_rate
        sig = (0.3 * np.sin(2 * np.pi * 220 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.7 * t))).astype(np.float32)
        self.tracks = {"OTon": {"id": "t1", "channels": channels, "type": "TT_Audio", "clips": [(clip_start, np.repeat(sig[:, None], channels, axis=1))]},
                       "Musik": {"id": "t2", "channels": 1, "type": "TT_Audio", "clips": []}}
        self.order = ["OTon", "Musik"]
        self.selected = ["OTon"]           # Spuren mit markierter Region (has_edit_selection)
        self.files, self.created_clips = {}, 0      # importierte Audiodateien (file_id → Ton), angelegte Teilclips
        self.track_selected = None         # Spurauswahl im Namensfeld; None = wie selected
        self.selection = (720000, 1080000)
        self.clip_list: dict[str, np.ndarray] = {}                   # importierte Clips, auch unbenutzte
        self.calls: list[str] = []
        self.fail_on: Optional[str] = None
        self.raise_on: dict[str, Exception] = {}                     # beliebige Ausnahme statt PTSL-Fehler
        self.spot_offset = 0                                         # simuliert ein Pro Tools, das versetzt einsetzt
        self.hook: Optional[Callable[[str], None]] = None
        self.transport, self.edit_mode = "TS_TransportStopped", "EMO_Slip"
        self._n = 2

    def _version(self) -> int:
        if not self.reachable: raise errors.pt_unreachable()
        return self.version

    def render(self, track: str, a: int, b: int) -> np.ndarray:
        tr = self.tracks[track]; out = np.zeros((b - a, tr["channels"]), np.float32)
        for start, data in tr["clips"]:                       # spätere Clips überschreiben frühere
            lo, hi = max(a, start), min(b, start + len(data))
            if hi > lo: out[lo - a:hi - a] = data[lo - start:hi - start]
        return out

    def _by_id(self, track_id: str) -> str:
        return next(n for n, t in self.tracks.items() if t["id"] == track_id)

    def _run(self, name: str, body: dict, timeout: float = 0) -> dict:
        self.calls.append(name); self.bodies.append((name, body))
        getattr(pt, "CId_" + name)                                   # den Befehl gibt es wirklich
        if hasattr(pt, name + "RequestBody"):                        # und die Anfrage passt zu Avids Protokolldefinition
            json_format.ParseDict(body, getattr(pt, name + "RequestBody")())
        if self.hook: self.hook(name)
        if not self.reachable: raise errors.pt_unreachable()
        if not self.session_open: raise errors.no_session()
        if name in self.raise_on: raise self.raise_on[name]
        if self.fail_on == name: raise errors.TiongError("pt_fehler", f"Pro Tools hat den Schritt „{name}“ abgelehnt.", 502)
        if name == "GetSessionName": return {"session_name": self.session_name}
        if name == "GetSessionPath": return {"session_path": {"path": str(self.root / self.session_name / f"{self.session_name}.ptx")}}
        if name == "GetSessionSampleRate": return {"sample_rate": f"SR_{self.sample_rate}"}
        if name == "GetSessionBitDepth": return {"current_setting": {16: "Bit16", 24: "Bit24", 32: "Bit32Float"}[self.bit_depth]}
        if name == "GetTrackList":
            tl = [{"name": n, "id": self.tracks[n]["id"], "type": self.tracks[n]["type"], "format": {1: "TF_Mono", 2: "TF_Stereo"}[self.tracks[n]["channels"]],
                   "track_attributes": {"is_selected": "SetExplicitly" if n in (self.track_selected if self.track_selected is not None else self.selected) else "None",
                                        "has_edit_selection": "SetExplicitly" if n in self.selected else "None"}} for n in self.order]
            return {"track_list": tl, "pagination_response": {"total": len(tl)}}
        if name == "GetTransportState": return {"current_setting": self.transport}
        if name == "GetEditMode": return {"current_setting": self.edit_mode}
        if name == "SetEditMode":
            self.edit_mode = body["edit_mode"]; return {}
        if name == "GetEditSelection": return {"in_time": str(self.selection[0]), "out_time": str(self.selection[1])}
        if name == "BounceTrack":
            track = self._by_id(body["src_track_id"])
            a, b = int(body["in_location"]["location"]), int(body["out_location"]["location"])
            assert body["location_info"]["directory"].endswith("/")
            p = Path(body["location_info"]["directory"]) / f"{body['file_name_prefix']}{track}.wav"
            sub = {"BDepth_16": "PCM_16", "BDepth_24": "PCM_24", "BDepth_32Float": "FLOAT"}[body["audio_info"]["bit_depth"]]
            wavio.write(p, self.render(track, a, b), self.sample_rate, sub)
            return {"file_paths": [str(p)]}
        if name == "ImportAudioToClipList":
            data, sr, _ = wavio.read(body["file_list"][0])
            assert sr == self.sample_rate, "Ergebnis hat nicht die Abtastrate der Session"
            files = []
            for ch in range(data.shape[1]):                          # Stereo ergibt wie in Pro Tools zwei Dateien mit je einem Clip
                cid = f"c{len(self.clip_list) + 1}"; self.clip_list[cid] = data[:, ch]
                fid = f"f{len(self.files) + 1}"; self.files[fid] = data[:, ch]
                files.append({"file_id": fid, "clip_id_list": [cid]})
            return {"file_list": [{"destination_file_list": files}]}
        if name == "CreateAudioClips":
            ids = []
            for e in body["clip_list"]:
                for ci in e["clip_info"]:
                    for k in ("src_start_point", "src_end_point"):
                        assert isinstance(ci[k]["position"], int), "Pro Tools nimmt Positionen nur als Zahl an"
                        assert ci[k]["time_type"] == "BTType_Samples"
                    assert "start_point" not in ci, "start/end_point allein ergeben in Pro Tools einen stummen Clip"
                    a, b = ci["src_start_point"]["position"], ci["src_end_point"]["position"]   # sichtbarer Teil der Datei
                    cid = f"c{len(self.clip_list) + 1}"; self.clip_list[cid] = self.files[ci["file_id"]][a:b]; ids.append(cid)
            self.created_clips += 1
            return {"clip_list": [{"clip_ids": ids}]}
        if name == "CreateNewTracks":
            self._n += 1
            new, after = body["track_name"], body["insertion_point_track_name"]
            self.tracks[new] = {"id": f"t{self._n}", "channels": _FORMAT[body["track_format"]], "type": "TT_Audio", "clips": []}
            self.order.insert(self.order.index(after) + 1, new)
            return {"created_track_ids": [self.tracks[new]["id"]], "created_track_names": [new]}
        if name == "SpotClipsByID":
            track = self._by_id(body["dst_track_id"])
            assert "Shuffle" not in self.edit_mode, "Spot im Shuffle-Modus verschiebt Material"
            data = np.stack([self.clip_list[c] for c in body["src_clips"]], axis=1)
            assert data.shape[1] == self.tracks[track]["channels"]
            self.tracks[track]["clips"].append((int(body["dst_location_data"]["location"]["location"]) + self.spot_offset, data))
            return {}
        if name == "DeleteTracks":
            for tid in body["track_ids"]:
                n = self._by_id(tid); del self.tracks[n]; self.order.remove(n)
            return {}
        if name == "SelectTracksByName":
            self.selected = list(body["track_names"]); return {}
        raise AssertionError(f"Mock kennt den Befehl {name} nicht")


_FORMAT = {"TF_Mono": 1, "TF_Stereo": 2}
