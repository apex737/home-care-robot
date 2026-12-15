// 평면도 설정 (map 좌표계, 단위 m, x 오른쪽 / y 위쪽)
// 지금 값은 Mock Robot 순찰 경로에 맞춘 임시값이다.
// 21일 SLAM 으로 지도(map_id)를 만든 뒤 방 경계를 실제 좌표로 바꾼다.

export const FLOORPLAN = {
  mapId: 'home-01',
  rooms: [
    { id: 'living', name: '거실', x: 0.0, y: -1.8, w: 2.2, h: 2.1 },
    { id: 'kitchen', name: '주방', x: 2.2, y: -1.8, w: 1.8, h: 2.1 },
    { id: 'bathroom', name: '욕실', x: 0.0, y: 0.3, w: 1.2, h: 1.9 },
    { id: 'bedroom', name: '침실', x: 1.2, y: 0.3, w: 2.8, h: 1.9 },
  ],
  // 누워도 되는 구역(경로 B 판단에서 제외). 화면에 옅게 표시만 한다.
  restZones: [{ name: '침대', x: 2.6, y: 1.2, w: 1.3, h: 0.9 }],
}

export const ROOM_NAME = Object.fromEntries(FLOORPLAN.rooms.map((r) => [r.id, r.name]))
