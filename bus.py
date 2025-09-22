from route import get_distance_between  # (현재 파일에서는 직접 사용하지 않지만, 외부 호환성 위해 유지)

# bus.py

class Bus:
    def __init__(self, bus_id, current_stop, max_capacity=15):
        self.bus_id = bus_id
        self.current_stop = current_stop

        # 상태
        self.onboard_customers = []
        self.route = []
        self.finished_customers = []

        # 누적 지표
        self.total_distance = 0.0
        self.total_travel_minutes = 0

        # 타임라인
        self.start_time = None
        self.end_time = None
        self.departure_time = None

        # 이동 상태
        self.next_stop = None
        self.is_moving = False

        # 보조 구조
        self.passed_stops = set()
        self._visited_edges = set()  # ✅ reset_counters에서 사용하던 필드, 여기서 초기화

        # 정원(항상 int)
        self.max_capacity = int(max_capacity)

    # ---------- Capacity / Boarding ----------
    def can_board_customer(self, n: int = 1) -> bool:
        """남은 좌석이 n명 이상인지 확인."""
        return (len(self.onboard_customers) + n) <= self.max_capacity

    def board_customer(self, customer, now_min):
        """정원 초과 방지 이중 가드."""
        if not self.can_board_customer(1):
            return False
        # 혹시 외부에서 잘못 호출해도 안전
        if len(self.onboard_customers) >= self.max_capacity:
            return False

        self.onboard_customers.append(customer)
        customer.pickup_time = now_min
        return True

    def drop_customer(self, stop, now_min):
        """현재 정류장에서 하차할 승객 처리."""
        dropped = [c for c in self.onboard_customers if c.getoff_stop == stop]
        if dropped:
            self.onboard_customers = [c for c in self.onboard_customers if c.getoff_stop != stop]
            # (고객, 하차시각) 기록
            self.finished_customers.extend((c, now_min) for c in dropped)
        return dropped

    # ---------- Movement ----------
    def start_move(self):
        self.is_moving = True

    def finish_move(self):
        self.is_moving = False
        self.next_stop = None

    def move_to_next_stop(self, stop, distance, arrival_time):
        """
        이동 결과를 반영.
        - 동일 엣지(출발,도착,도착시각) 중복 반영 방지로 거리 과누적을 막음
        - 시간 누적은 arrival_time 기반으로 계산
        """
        # 거리 중복 가산 방지
        edge_key = (self.current_stop, stop, arrival_time)
        if edge_key not in self._visited_edges:
            # distance는 float 변환 안전 처리
            try:
                self.total_distance += float(distance)
            except (TypeError, ValueError):
                # distance가 None/NaN이면 거리 가산 생략
                pass
            self._visited_edges.add(edge_key)

        # 시간 누적 (이전 end_time이 존재하면 차이만큼 가산)
        if self.end_time is None:
            # 첫 이동이면 start_time 초기화
            self.start_time = arrival_time
        else:
            dt = max(0, int(arrival_time - self.end_time))
            self.total_travel_minutes += dt

        # 상태 업데이트 (중복 호출이어도 최종 상태를 일관되게 유지)
        self.current_stop = stop
        self.end_time = arrival_time

    # ---------- Misc ----------
    def is_idle(self):
        """대기 상태 판단: 정차 중이고 다음 목적지 없고 탑승객이 없을 때."""
        return (not self.is_moving) and (self.next_stop is None) and (len(self.onboard_customers) == 0)

    def reset_counters(self):
        """시뮬 시작/재시작 시 누적값 초기화 (과누적 방지)."""
        self.total_distance = 0.0
        self.total_travel_minutes = 0
        self.start_time = None
        self.end_time = None
        self.passed_stops.clear()
        self._visited_edges.clear()
