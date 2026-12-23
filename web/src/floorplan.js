// 데모 무대 평면도 (map 좌표계, 단위 m, x 오른쪽 / y 위쪽)
// 12/22 실물 지도 real-home.pgm (117×53칸, 0.05 m/칸) 기준. 벽 위치는 지도에서 뽑은 값.
// 원점은 팀원이 준 지도 화면의 축 눈금으로 계산했다 — real-home.yaml 의 origin 과 다르면 MAP_IMAGE.origin 만 고친다.

export const MAP_IMAGE = {
  src: '/maps/real-home.png', // web/public/maps (벽 = 진회색, 빈 곳 = 흰색, 모르는 곳 = 투명)
  resolution: 0.05,
  width: 117,
  height: 53,
  origin: { x: -4.015, y: -2.378 }, // 지도 왼쪽 아래 모서리의 map 좌표
}

export const FLOORPLAN = {
  mapId: 'home-01',
  // 벽 안쪽 기준. 침실(왼쪽)·거실(오른쪽) 사이 칸막이는 x ≈ -1.465, 위쪽 벽에서 y ≈ -0.70 까지 (아래는 통로)
  rooms: [
    { id: 'bedroom', name: '침실', x: -2.35, y: -1.2, w: 0.885, h: 1.4 },
    { id: 'living', name: '거실', x: -1.465, y: -1.2, w: 1.695, h: 1.4 },
  ],
  // 누워도 되는 구역(침대). 실물 rooms 파일의 lying_allowed_zones 값을 받으면 넣는다.
  restZones: [],
  // 표시용 지점. HOME 은 로봇 명세(12/22)의 docked=true 예시 자세 — 오른쪽 벽을 보고 선다.
  // 할머니 자리(med_spot)는 rooms 파일 값을 받으면 넣는다.
  spots: [
    { id: 'home', name: 'HOME', x: 0.185, y: -0.17 },
  ],
}

// 관제의 mmWave 버튼이 보내는 고정 좌표. 인형이 라이다에 안 보여서 좌표가 어긋나면 로봇이 밟을 수 있으므로
// 입력 칸 없이 이 값 하나만 쓴다. 실물 지도에서 인형 위치를 받기 전까지는 null (버튼 비활성).
// 옛 값 (-0.5, 0.5) 은 새 지도 밖이라 로봇이 target_out_of_map 으로 거절한다.
export const MMWAVE_TARGET = null

export const ROOM_NAME = Object.fromEntries(FLOORPLAN.rooms.map((r) => [r.id, r.name]))
