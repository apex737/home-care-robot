"""문 경유점 (12/22): 다른 방으로 갈 때 지금 방 쪽 문 앞 지점을 먼저 거친다."""
import math

from tb3_nav.rooms import RoomMap

DATA = {'rooms': {'living': [[-1.44, -1.1], [0.32, -1.1], [0.32, 0.45], [-1.44, 0.45]],
                  'bedroom': [[-2.44, -1.1], [-1.44, -1.1], [-1.44, 0.45], [-2.44, 0.45]]},
        'doors': [{'at': [-1.45, -0.71], 'axis': 0.0, 'approach': 0.30}]}


def test_living_to_bedroom_goes_via_living_side_of_door_facing_bedroom():
    w = RoomMap(DATA).door_waypoint((-0.6, -0.5), (-2.12, -0.6))
    assert math.isclose(w[0], -1.15) and math.isclose(w[1], -0.71) and math.isclose(abs(w[2]), math.pi)


def test_bedroom_to_living_goes_via_bedroom_side_facing_living():
    w = RoomMap(DATA).door_waypoint((-2.1, -0.3), (-0.26, -0.16))
    assert math.isclose(w[0], -1.75) and math.isclose(w[2], 0.0)


def test_same_room_or_already_at_door_has_no_waypoint():
    m = RoomMap(DATA)
    assert m.door_waypoint((-2.1, -0.3), (-1.6, 0.1)) is None
    assert m.door_waypoint((-1.16, -0.70), (-2.12, -0.6)) is None
    assert RoomMap({'rooms': DATA['rooms']}).door_waypoint((-0.6, -0.5), (-2.12, -0.6)) is None
