"""Independent full-board samples. Includes idle and other GPU consumers."""
import subprocess
from threading import Thread
from time import perf_counter


class Board:
    def __enter__(self):
        self.samples = []
        try:
            self.child = subprocess.Popen(
                ["nvidia-smi", "--id=0", "--query-gpu=power.draw,memory.used,utilization.gpu",
                 "--format=csv,noheader,nounits", "-lms", "500"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except FileNotFoundError:
            self.child = None
            return self
        self.thread = Thread(target=self.read, daemon=True)
        self.thread.start()
        return self

    def read(self):
        for row in self.child.stdout:
            try:
                power, used, util = map(float, row.split(","))
                self.samples.append([perf_counter(), power, used, util])
            except ValueError:
                continue

    def __exit__(self, *args):
        if self.child:
            self.child.terminate()
            self.child.wait(timeout=5)
            self.thread.join(timeout=2)
            self.child.stdout.close()

    def observe(self, result, rows, epoch, elapsed):
        points = [[round(t-epoch, 4), w, mem, util] for t, w, mem, util in self.samples
                  if epoch <= t <= epoch + elapsed]
        info = dict(interval_ms=500, idle_subtracted=False, samples=points,
                    columns=["offset_s", "watts", "used_mib", "util_pct"])
        if points:
            info["peak_used_mib"] = max(p[2] for p in points)
        covered = sum(b[0]-a[0] for a, b in zip(points, points[1:]) if b[0]-a[0] < 1)
        info["unsampled_s"] = max(0, elapsed-covered)
        if result["success"] and covered >= elapsed * .9:
            wh = sum((a[1]+b[1]) * .5 * (b[0]-a[0]) / 3600
                     for a, b in zip(points, points[1:]) if b[0]-a[0] < 1)
            info["sampled_wh_per_1000"] = wh * 1000/result["success"]
        result["board"] = info
