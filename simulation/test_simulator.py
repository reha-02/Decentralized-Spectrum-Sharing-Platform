from spectrum_simulator import Allocation, allocate, utilization

def test_conflicts_are_per_resource_and_allow_adjacent_windows():
    occupied=[Allocation(1,10,20,"buyer-a")]
    assert not allocate(occupied, Allocation(1,19,25,"buyer-b"))
    assert allocate(occupied, Allocation(2,19,25,"buyer-b"))
    assert allocate(occupied, Allocation(1,20,25,"buyer-b"))

def test_utilization_is_time_weighted():
    assert utilization([Allocation(1,10,20,"a")],1,0,20)==50
