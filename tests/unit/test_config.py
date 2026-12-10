from ne_loadforecast.config import Topology


def test_topology_has_19_zones(topology: Topology) -> None:
    zones = topology.zones()
    assert len(zones) == 19
    assert len(topology.bas["NYIS"].zones) == 11
    assert len(topology.bas["ISNE"].zones) == 8


def test_ids_are_unique(topology: Topology) -> None:
    zone_ids = [z.id for z in topology.zones()]
    station_ids = [s.id for _, s in topology.stations()]
    assert len(zone_ids) == len(set(zone_ids))
    assert len(station_ids) == len(set(station_ids))


def test_station_weights_sum_to_one(topology: Topology) -> None:
    for z in topology.zones():
        assert abs(sum(s.weight for s in z.stations) - 1.0) < 1e-9, z.id


def test_zone_ids_prefixed_by_ba(topology: Topology) -> None:
    for zone_id, ba in topology.zone_ba().items():
        assert zone_id.startswith(f"{ba}.")
