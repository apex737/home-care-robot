// 데모 무대 평면도 (map 좌표계, 단위 m, x 오른쪽 / y 위쪽)
// 12/15 터틀봇 인계 — 시뮬레이션(Gazebo) 기준 값. 12/21 실물 지도(SLAM)를 만든 뒤 다시 받아 바꾼다.

export const FLOORPLAN = {
  mapId: 'home-01',
  rooms: [
    { id: 'living', name: '거실', x: -1.0, y: -1.0, w: 1.8, h: 2.0 },
    { id: 'bedroom', name: '침실', x: 0.8, y: -1.0, w: 1.2, h: 2.0 },
  ],
  // 누워도 되는 구역(경로 B 판단에서 제외). 화면에 점선으로 표시만 한다.
  restZones: [{ name: '침대', x: 1.625, y: 0.475, w: 0.3, h: 0.45 }],
  // 표시용 지점
  spots: [
    { id: 'home', name: 'HOME', x: -0.4, y: -0.925 },
    { id: 'med', name: '할머니 자리', x: -0.6, y: 0.6 },
  ],
}

// 관제의 mmWave 버튼이 보내는 고정 좌표. 인형이 라이다에 안 보여서 좌표가 어긋나면 로봇이 밟을 수 있으므로
// 입력 칸 없이 이 값 하나만 쓴다. 12/21 실물 값으로 바꾼다.
export const MMWAVE_TARGET = { x: -0.5, y: 0.5 }

export const ROOM_NAME = Object.fromEntries(FLOORPLAN.rooms.map((r) => [r.id, r.name]))
