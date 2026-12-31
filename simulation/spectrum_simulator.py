"""Scheduling-only simulator; it never models or controls radio transmission."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Allocation:
    resource_id: int
    start: int
    end: int
    buyer: str

def allocate(existing: list[Allocation], request: Allocation) -> bool:
    if request.start < 0 or request.end <= request.start or not request.buyer:
        return False
    return not any(x.resource_id == request.resource_id and request.start < x.end and request.end > x.start for x in existing)

def utilization(existing: list[Allocation], resource_id: int, start: int, end: int) -> float:
    if end <= start: raise ValueError("end must follow start")
    occupied = sum(max(0, min(end, x.end) - max(start, x.start)) for x in existing if x.resource_id == resource_id)
    return min(100.0, occupied / (end - start) * 100)
