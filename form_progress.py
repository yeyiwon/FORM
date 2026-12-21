"""Per-request timing estimates. No scene data or paths leave the worker."""

import os
import re
import sys
from collections import OrderedDict
from threading import Lock
from time import monotonic

LABELS = {
    "upload": "파일 확인",
    "parse": "SketchUp 파일 읽기",
    "geometry": "보이는 면과 재질 변환",
    "pack": "3D 모델 구성",
    "bake": "렌더 데이터 준비",
    "setup": "렌더 엔진 준비",
    "light": "빛과 반사 계산",
    "ink": "책 표지와 글자 보호",
    "surface": "재질과 깊이 분석",
    "model": "로컬 AI 불러오기",
    "infer": "로컬 AI 처리",
    "compose": "원본 경계 검증과 합성",
    "send": "결과 전송",
    "reuse": "동일한 결과 불러오기",
}

# Starting estimates for the first run only. Replace with measurements from
# completed stages of comparable requests during this server's lifetime.
history = OrderedDict()


class Progress:
    def __init__(self, key, size, clock=monotonic):
        self.key, self.clock = key, clock
        self.lock = Lock()
        self.started = self.since = clock()
        self.high = self.fraction = 0
        self.detail = ""
        self.tile = 0
        self.deadline = None
        self.measured = False
        self.sample_time = 0
        self.profile = ("skp", size)
        self.plan = dict(
            upload=0.4,
            parse=max(0.2, size / 6e6),
            geometry=max(0.25, size / 12e6),
            pack=max(0.2, size / 85e6),
            send=0.4,
        )
        self.stage = "upload"

    def render(self, camera, cycles):
        w, h, s = (camera[k] for k in ("width", "height", "samples"))
        if not all(type(x) is int and 0 < x <= 8192 for x in (w, h, s)):
            raise ValueError("Invalid dimensions")
        pixels = w * h / (3840 * 2560)
        ai, photo = bool(camera.get("ai")), bool(camera.get("photoAI"))
        # First-run budgets from the 4K library benchmark. The AI input
        # uses the same tile layout at 4K and 8K, unlike Cycles.
        metal = sys.platform == "darwin" and camera.get("device") != "cpu"
        inference = 122 if metal else 180
        if metal and os.environ.get("FORM_MPS_FP32") != "1":
            try:
                if os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") >= 48 * 1024**3:
                    inference = 64
            except (OSError, ValueError, AttributeError):
                pass
        plan = {
            "bake": 1.3,
            "setup": 2 if metal else 5,
            "light": 1 + (43 if metal else 58) * pixels * s / 32,
        }
        if cycles:
            plan.update(ink=1 + 3 * pixels)
        if photo:
            plan.update(surface=1 + 2 * pixels)
        if ai:
            plan.update(
                model=11,
                infer=inference if photo else 45,
                compose=1 + 3 * pixels,
            )
        plan.update(send=0.5)
        with self.lock:
            self.high = 0
            self.profile = ("render", w, h, s, cycles, ai, photo)
            self.plan = plan
            self.stage = "bake"
            self.since = self.clock()

    def samples(self, message):
        # Cycles repeats the previous tile's last sample at each boundary.
        sample = re.search(r"Sample (\d+)/(\d+)", message)
        if not sample or self.stage not in ("light", "ink", "surface"):
            return
        step, steps = map(int, sample.groups())
        tiles = re.search(r"Rendered (\d+)/(\d+) Tiles", message)
        tile, count = map(int, tiles.groups()) if tiles else (0, 1)
        if not steps or tile >= count:
            return
        if tile != self.tile and step == steps and steps > 1:
            self.tile = tile
            return
        self.tile = tile
        self.measured = True
        self.sample_time = self.clock() - self.since
        self.fraction = max(self.fraction, 0.94 * (tile + step / steps) / count)
        if step:
            self.detail = (
                f" · {tile + 1}/{count} 구역" if count > 1 else ""
            ) + f" · {step}/{steps} 샘플"
        eta = re.search(r"Remaining: ([0-9:.]+)", message)
        if eta:
            seconds = 0
            for value in eta.group(1).split(":"):
                seconds = seconds * 60 + float(value)
            self.deadline = self.clock() + seconds

    def __call__(self, message):
        if not message:
            return
        stage, *data = message.split()
        with self.lock:
            if stage == "samples":
                return self.samples(message)
            if stage == "reuse":
                self.plan = {"reuse": 0.1, "send": 0.2}
                self.stage = stage
                self.since = self.clock()
                return
            if stage not in self.plan:
                return
            if stage != self.stage:
                duration = self.clock() - self.since
                if duration > 0.05 and self.stage not in ("send", "reuse"):
                    history[self.profile, self.stage] = duration
                    if len(history) > 128:
                        history.popitem(last=False)
                self.stage, self.since = stage, self.clock()
                self.fraction, self.detail = 0, ""
                self.tile, self.measured, self.deadline = 0, False, None
            if stage == "infer" and len(data) == 4:
                self.measured = True
                self.sample_time = self.clock() - self.since
                tile, count, step, steps = map(int, data)
                # Reserve part of each tile for VAE decode and writing.
                self.fraction = (tile + 0.92 * step / max(1, steps)) / max(1, count)
                self.detail = f" · {tile + 1}/{count} 구역"
                if step:
                    self.detail += f" · {step}/{steps} 단계"

    def snapshot(self):
        with self.lock:
            now = self.clock()
            elapsed = now - self.since
            names = list(self.plan)
            pos = names.index(self.stage)
            costs = [history.get((self.profile, k), self.plan[k]) for k in names]
            cost = costs[pos]
            if self.deadline is not None:
                cost = elapsed + max(0, self.deadline - now) + 1
                fraction = self.fraction
            elif self.measured and not self.fraction:
                fraction = 0
            elif self.fraction:
                # Actual denoising steps supersede the prior. Blend in measured
                # throughput to avoid extrapolating from shader warmup alone.
                blend = min(1, self.fraction * 3)
                cost += (self.sample_time / self.fraction - cost) * blend
                fraction = self.fraction
            else:
                fraction = min(0.9, elapsed / cost)
            remaining = sum(costs[pos + 1 :]) + max(0, cost - elapsed)
            ratio = (sum(costs[:pos]) + costs[pos] * fraction) / sum(costs)
            self.high = min(99, max(self.high, int(100 * ratio)))
            overdue = elapsed > cost * 1.2 and self.deadline is None
            return dict(
                label=LABELS[self.stage] + self.detail,
                percent=self.high,
                elapsed=int(now - self.started),
                eta=None if overdue else max(1, round(remaining)),
            )
