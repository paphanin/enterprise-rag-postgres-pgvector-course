"""Single owner, fixed admission and per-item expiry for synchronous inference."""
from concurrent.futures import Future
from dataclasses import dataclass
from queue import Empty, Queue
from threading import BoundedSemaphore, Event, Thread
from time import monotonic, sleep


class Busy(Exception):
    pass


@dataclass
class Job:
    text: str
    deadline: float
    queued: float
    result: Future


class EncoderQueue:
    def __init__(self, provider, capacity, batch=1, test_delay=0):
        self.provider, self.batch, self.delay = provider, batch, test_delay
        self.slots = BoundedSemaphore(capacity)
        self.queue = Queue(maxsize=capacity)
        self.stop = Event()
        self.worker = Thread(target=self.run, daemon=True)
        self.worker.start()

    def submit(self, text, deadline):
        if self.stop.is_set() or not self.slots.acquire(blocking=False):
            raise Busy
        job = Job(text, deadline, monotonic(), Future())
        self.queue.put_nowait(job)
        return job.result

    def close(self):
        self.stop.set()
        self.worker.join(timeout=5)

    def collect(self):
        first = self.queue.get(timeout=0.05)
        jobs = [first]
        until = min(first.deadline, first.queued + .002)
        while len(jobs) < self.batch:
            try:
                job = self.queue.get(timeout=max(0, until - monotonic()))
            except Empty:
                break
            until = min(until, job.deadline)
            jobs.append(job)
        return jobs

    def run(self):
        while not self.stop.is_set() or not self.queue.empty():
            try:
                jobs = self.collect()
            except Empty:
                continue
            active = []
            try:
                for job in jobs:
                    if job.result.set_running_or_notify_cancel():
                        if job.deadline <= monotonic() or self.stop.is_set():
                            job.result.set_exception(TimeoutError())
                        else:
                            active.append(job)
                if not active:
                    continue
                start = monotonic()
                if self.delay:
                    sleep(self.delay / 1000)
                vectors, stats = self.provider.queries([j.text for j in active])
                end = monotonic()
                if len(vectors) != len(active):
                    raise ValueError("Wrong output count")
                for i, job in enumerate(active):
                    if end > job.deadline:
                        job.result.set_exception(TimeoutError())
                    else:
                        job.result.set_result((vectors[i], dict(stats, batch=len(active),
                            queue=(start - job.queued) * 1000, embedding=(end - start) * 1000)))
            except Exception as exc:
                for job in active:
                    if not job.result.done():
                        job.result.set_exception(exc)
            finally:
                for _ in jobs:
                    self.slots.release()
