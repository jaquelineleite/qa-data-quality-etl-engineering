"""Process-local operational metrics; no incident identifiers or payloads."""
from collections import Counter
from threading import Lock
from time import perf_counter

OUTCOMES = frozenset({"skipped", "review_required", "reviewed", "created",
                      "existing", "publication_unconfirmed", "error"})


class IncidentMetrics:
    def __init__(self, clock=perf_counter):
        self.clock = clock
        self._lock = Lock()
        self._counts = Counter()
        self._duration = 0.0
        self._publication_duration = 0.0
        self._publication_calls = 0

    def record(self, outcome, duration, publication_duration=None):
        if outcome not in OUTCOMES:
            outcome = "error"
        with self._lock:
            self._counts[outcome] += 1
            self._duration += max(0.0, duration)

            if publication_duration is not None:
                self._publication_calls += 1
                self._publication_duration += max(0.0, publication_duration)

    def snapshot(self):
        with self._lock:
            counts = dict(self._counts)
            total = sum(counts.values())
            confirmed = counts.get("created", 0) + counts.get("existing", 0)
            attempts = self._publication_calls
            return {
                "flow_executions": total,
                "outcomes": counts,
                "mean_processing_ms": self._duration * 1000 / total if total else None,
                "publication_attempts": attempts,
                "publication_confirmed": confirmed,
                "publication_confirmation_rate": confirmed / attempts if attempts else None,
                "mean_publication_ms": self._publication_duration * 1000 / attempts if attempts else None,
                "existing_incident_matches": counts.get("existing", 0),
            }


METRICS = IncidentMetrics()
