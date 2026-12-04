"""Local integration tests; Pexels HTTP and Whisper are mocked, FFmpeg is real."""
import io
import math
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from musicvideo import karaoke, lyrics, pexels
from server import karaoke as api


def tone(hz, duration=4):
    with io.BytesIO() as data:
        with wave.open(data, "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            f.writeframes((2000*np.sin(2*np.pi*hz*np.arange(round(16000*duration))/16000)).astype("<i2").tobytes())
        return data.getvalue()


class KaraokeTest(unittest.TestCase):
    def test_offset(self):
        rng = np.random.default_rng(131)
        guide = rng.normal(size=16*16000).astype("float32")
        beat = np.r_[np.zeros(1600, dtype="float32"), guide[:-1600]]
        self.assertAlmostEqual(karaoke.offset_seconds(guide, beat), .1, places=3)

    def test_api_key_and_cache(self):
        with tempfile.TemporaryDirectory() as d, patch.object(pexels.requests, "get") as req:
            r = req.return_value.__enter__.return_value
            r.status_code = 200
            r.json.return_value = {"videos": [{"id": 123}]}
            px = pexels.Pexels("fake-key", Path(d))
            self.assertEqual(px.search("spring"), [{"id": 123}])
            self.assertEqual(px.search("spring"), [{"id": 123}])
            req.assert_called_once()
            self.assertEqual(req.call_args.kwargs["headers"], {"Authorization": "fake-key"})
            self.assertEqual(req.call_args.args[0], "https://api.pexels.com/v1/videos/search")

    def test_collect_never_reuses(self):
        def hit(i):
            return {"id": i, "duration": 21, "video_files": [
                {"width": 1280, "height": 720, "file_type": "video/mp4",
                 "link": "https://videos.pexels.com/video-files/test.mp4"}]}
        px = pexels.Pexels("fake-key", Path(self.tmp))
        with patch.object(px, "search", return_value=[hit(1), hit(1), hit(2), hit(3), hit(4)]), patch.object(px, "download"):
            rows = px.collect([("spring", 1)], 44, 1, Path(self.tmp), excluded={2})
            self.assertEqual([c["id"] for c in rows], [1, 3, 4])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.tmp = self.dir.name

    def tearDown(self):
        self.dir.cleanup()

    def test_real_solid_render_via_route(self):
        app = FastAPI()
        app.include_router(api.router)
        client = TestClient(app)
        self.assertIn("Tạo video Karaoke", client.get("/karaoke").text)
        self.assertIn("FormData", client.get("/karaoke.js").text)
        ref = [[{"text":"Mùa", "start":1.0, "end":1.45},
                {"text":"xuân", "start":1.45, "end":2.2}]]
        with patch.object(api, "JOBS", Path(self.tmp)), patch.object(lyrics, "transcribe", return_value=ref), patch.object(lyrics, "correct_with_reference", return_value=(ref, 0)):
            response = client.post("/api/karaoke/jobs", data={"title":"Mùa Xuân","lyrics":"Mùa xuân","background":"solid","offset":"0"},
                                   files={"guide":("voice.wav",tone(660),"audio/wav"),"backing":("beat.wav",tone(440),"audio/wav")})
            self.assertEqual(response.status_code, 202, response.text)
            ident = response.json()["id"]
            for _ in range(180):
                out = client.get("/api/karaoke/jobs/"+ident).json()
                if out["status"] != "running":
                    break
                time.sleep(.15)
            self.assertEqual(out["status"],"done",out)
            m = client.get(out["video"])
            self.assertEqual(m.status_code,200)
            self.assertIn(b"ftyp",m.content[:20])
            self.assertEqual(client.get(out["credits"]).json(), [])
            output = Path(self.tmp) / ident
            karaoke.ffmpeg(output, "-i", "karaoke.mp4", "-vn", "-ac", "1", "-ar", "16000", "verify.wav")
            with wave.open(str(output / "verify.wav")) as f:
                samples = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")
            freq = np.argmax(abs(np.fft.rfft(samples))) * 16000 / len(samples)
            self.assertAlmostEqual(freq, 440, delta=1.5)

    def test_real_two_scene_dissolve(self):
        root = Path(self.tmp)
        for i,color in enumerate(("blue", "green")):
            karaoke.ffmpeg(root,"-f","lavfi","-i",f"color=c={color}:r=24:s=320x180:d=2",
                            "-c:v","libx264",f"c{i}.mp4")
        (root/"beat.wav").write_bytes(tone(440,3))
        (root/"karaoke.ass").write_text(karaoke.ass_text([[{"text":"Chữ", "start":1.2,"end":2.4}]],3,"Xuân"),encoding="utf-8")
        karaoke.render(root, "beat.wav", 3, [{"path":"c0.mp4","seconds":2},{"path":"c1.mp4","seconds":2}])
        self.assertGreater((root/"karaoke.mp4").stat().st_size,1000)

if __name__ == "__main__":
    unittest.main()
