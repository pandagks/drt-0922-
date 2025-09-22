from parameters import load_fixed_customers
from customer import Customer
from utils import get_distance_between, calculate_cost
from bus import Bus
from ga_optimizer import run_ga
from statistics import mean, stdev
import heapq
import pandas as pd
import streamlit as st
import folium


class Simulation:
    def __init__(self, bus_capacity=40, allow_auto_dispatch=False, max_fleet_size=1):
        self.buses = []
        self.waiting_customers = {}
        self.current_time = 300  # 5:00부터 시작
        self.bus_counter = 1
        self.total_distance_across_runs = 0
        self.total_time_across_runs = 0
        self.fitness_all = []
        self.abandoned_customers = 0
        self.bus_capacity = bus_capacity
        self.allow_auto_dispatch = allow_auto_dispatch
        self.max_fleet_size = max_fleet_size
        self._debug = False  # 필요시 True

    def _log(self, *a):
        if self._debug:
            print(*a)

    def generate_customers(self):
        # 안전 초기화
        if not hasattr(self, "customers") or self.customers is None:
            self.customers = []
        if not hasattr(self, "waiting_customers") or self.waiting_customers is None:
            self.waiting_customers = {}

        fixed_customers = load_fixed_customers()
        # 유효한 O-D만 수용
        for customer in fixed_customers:
            if customer.boarding_stop != customer.getoff_stop:
                self.customers.append(customer)
                self.waiting_customers.setdefault(customer.boarding_stop, []).append(customer)

    def run(self):
        self.generate_customers()

        # --- run을 여러 번 부를 때 총합이 누적되지 않도록 초기화 ---
        self.total_distance_across_runs = 0
        self.total_time_across_runs = 0

        # 초기 1대 투입(필요 시만 추가 증차)
        if not self.buses:
            self.buses.append(
                Bus(bus_id="Bus1", current_stop="00_오이도차고지", max_capacity=self.bus_capacity)
            )

        total_route_summury = {}

        # 05–22시(시간대 루프)
        for hour in range(5, 23):
            hour_min = hour * 60
            hourly_customers = [c for c in self.customers if hour_min <= c.time < hour_min + 60]
            hourly_ids = {c.customer_id for c in hourly_customers}
            remaining_customers = hourly_customers.copy()

            pairs = [(c.boarding_stop, c.getoff_stop) for c in hourly_customers]
            if not pairs:
                continue

            stops_to_visit, fitness_with_return, distance, minutes = run_ga(pairs, verbose=True)

            # GA 요약값은 화면용/기록용으로만 사용(시뮬 누적과 이중 집계 금지)
            self.fitness_all.extend(fitness_with_return)

            # 탑승/하차 인원 요약
            boarding_count = {}
            getoff_count = {}
            for c in hourly_customers:
                boarding_count[c.boarding_stop] = boarding_count.get(c.boarding_stop, 0) + 1
                getoff_count[c.getoff_stop] = getoff_count.get(c.getoff_stop, 0) + 1

            route_summary = []
            for stop in stops_to_visit:
                board = boarding_count.get(stop, 0)
                drop = getoff_count.get(stop, 0)
                label = stop
                info = []
                if board > 0:
                    info.append(f"{board}승차")
                if drop > 0:
                    info.append(f"{drop}하차")
                if info:
                    label += f"({', '.join(info)})"
                route_summary.append(label)

            print(f"[{hour}시 사이클] 방문 경로: {' → '.join(route_summary)}")
            total_route_summury[f'{hour}'] = route_summary

            # --- 같은 시간대·같은 버스의 동일 엣지(prev→stop) 거리 중복 방지 ---
            edge_seen = {}  # dict[bus_id] -> set[(prev, stop)]

            bus_index = 0
            # 안전-탈출용 하드 리밋: 한 시간대 내 이벤트 라운드 상한
            round_guard = 0
            ROUND_GUARD_LIMIT = 10000

            while remaining_customers:
                round_guard += 1
                if round_guard > ROUND_GUARD_LIMIT:
                    self._log(f"[GUARD] round limit hit at hour={hour}")
                    break

                if bus_index >= len(self.buses):
                    # 자동 증차 허용 & 최대 차량 수 미만일 때 새 버스
                    if self.allow_auto_dispatch and len(self.buses) < self.max_fleet_size:
                        self.bus_counter += 1
                        new_bus = Bus(
                            bus_id=f"Bus{self.bus_counter}",
                            current_stop="00_오이도차고지",
                            max_capacity=self.bus_capacity
                        )
                        self.buses.append(new_bus)
                    else:
                        # 증차 금지면 보유 버스로 순환
                        bus_index = 0

                bus = self.buses[bus_index]
                bus_index += 1

                if bus.bus_id not in edge_seen:
                    edge_seen[bus.bus_id] = set()

                # 아직 이 시간대에서 미완료인 고객 id 집합
                unfinished_ids = {c.customer_id for c in remaining_customers}

                # 루트 한 바퀴 돌면서 진행 여부
                progress_any = False

                # GA가 준 방문 순서대로 주행
                for i, stop in enumerate(stops_to_visit):
                    # 이동(이전 정류장에서 현재 정류장까지)
                    if i > 0:
                        prev = stops_to_visit[i - 1]
                        dist = get_distance_between(prev, stop)
                        edge_key = (prev, stop)

                        if edge_key not in edge_seen[bus.bus_id]:
                            if dist is None:
                                # 거리 정보 없으면 최소 1분 경과만
                                self.current_time += 1
                            else:
                                # 거리/시간 반영
                                bus.total_distance += dist
                                dt = max(1, int(dist * 3))
                                self.current_time += dt
                                bus.total_travel_minutes += dt
                            edge_seen[bus.bus_id].add(edge_key)
                            progress_any = True
                        else:
                            # 같은 엣지 재통과: '시간'만 흘림(거리 중복 방지)
                            if dist is None:
                                self.current_time += 1
                            else:
                                dt = max(1, int(dist * 3))
                                self.current_time += dt
                            self._log(f"[INFO] {bus.bus_id} 재통과 prev={prev}→stop={stop} (거리 미가산, 시간만 진행)")
                            progress_any = True

                    # 정차 처리
                    bus.current_stop = stop

                    # 1) 하차 먼저
                    dropped = bus.drop_customer(stop, self.current_time)
                    for c in dropped:
                        c.dropoff_time = self.current_time
                        hour_, minute_ = divmod(self.current_time, 60)
                        print(f"[{hour_:02d}:{minute_:02d}] {c.customer_id}번 고객 하차 @ {stop} ({bus.bus_id})")
                        progress_any = True

                    # 2) 대기열에서 탑승할 고객 선별
                    waiting_list = list(self.waiting_customers.get(stop, []))

                    # 시간대 적합 + 45분 이내 대기만 탑승 후보
                    eligible = []
                    for c in waiting_list:
                        wait_time = self.current_time - c.time
                        if (c.customer_id in hourly_ids) and (c.time <= self.current_time) and (wait_time <= 45):
                            eligible.append(c)
                        elif wait_time > 45:
                            # 포기 처리
                            try:
                                self.waiting_customers[stop].remove(c)
                            except ValueError:
                                pass
                            self.abandoned_customers += 1
                            # remaining_customers에서도 제거
                            remaining_customers = [x for x in remaining_customers if x.customer_id != c.customer_id]
                            hour_, minute_ = divmod(self.current_time, 60)
                            print(f"[{hour_:02d}:{minute_:02d}] {c.customer_id}번 고객 대기 {wait_time}분 초과 포기 @ {stop}")

                    # 3) 정원 체크(이중 가드)
                    onboard = len(bus.onboard_customers)
                    slots = bus.max_capacity - onboard
                    if slots > 0 and eligible:
                        # FIFO(도착 순) 탑승: 이미 waiting_list가 누적이라면 원본 순서 유지
                        to_board = eligible[:slots]
                        for c in to_board:
                            # 과적 절대 방지(안전 가드)
                            if len(bus.onboard_customers) >= bus.max_capacity:
                                self._log(f"[WARN] capacity guard tripped before board: {bus.bus_id}")
                                break
                            ok = bus.board_customer(c, self.current_time)
                            if ok:
                                # 대기열 제거
                                try:
                                    self.waiting_customers[stop].remove(c)
                                except ValueError:
                                    pass
                                c.pickup_time = self.current_time
                                hour_, minute_ = divmod(self.current_time, 60)
                                print(f"[{hour_:02d}:{minute_:02d}] {c.customer_id}번 고객 탑승 @ {stop} → 하차 {c.getoff_stop} ({bus.bus_id})")
                                progress_any = True
                            else:
                                # 혹시 내부에서 좌석 체크 실패 반환 시 경고 및 스킵
                                self._log(f"[WARN] board_customer=False (capacity or state) cust={c.customer_id} bus={bus.bus_id}")

                # 한 바퀴 동안 아무 일도 없으면 교착 회피: 1분 경과
                if not progress_any:
                    self.current_time += 1

                # === 모든 버스의 완료 고객을 합쳐서 남은 고객 재계산 ===
                finished_ids = set()
                for b in self.buses:
                    if hasattr(b, "finished_customers"):
                        finished_ids |= {cust.customer_id for (cust, _) in b.finished_customers}
                remaining_customers = [c for c in remaining_customers if c.customer_id not in finished_ids]

            # 시간대 끝: 다음 시간으로 넘어가기 전 차고지 복귀(여유 있을 때만)
            next_hour = (hour + 1) * 60 if hour < 22 else None
            if next_hour:
                time_gap = next_hour - self.current_time
                if time_gap >= 15:
                    for bus in self.buses:
                        if bus.current_stop != "00_오이도차고지":
                            dist = get_distance_between(bus.current_stop, "00_오이도차고지")
                            if dist:
                                bus.total_distance += dist
                                self.current_time += int(dist * 3)
                                bus.current_stop = "00_오이도차고지"
                                hour_, minute_ = divmod(self.current_time, 60)
                                print(f"[{hour_:02d}:{minute_:02d}] {bus.bus_id} 오이도차고지 복귀")
                else:
                    hour_, minute_ = divmod(self.current_time, 60)
                    print(f"[{hour_:02d}:{minute_:02d}] 대기 없이 다음 시간대 진입 예정")

        print("\n=== 시뮬레이션 종료 ===")

        print("[GA 최종 요약]")  # (생략)

        print("\n[고객별 대기 시간 요약]")
        total_waiting = 0
        count = 0
        for customer in self.customers:
            if hasattr(customer, 'pickup_time'):
                wait = customer.pickup_time - customer.time
                total_waiting += wait
                count += 1
                h, m = divmod(wait, 60)
                print(f"Customer {customer.customer_id}: 대기 {wait}분 ({h:02d}:{m:02d})")
        if count:
            avg = total_waiting / count
            h, m = divmod(int(avg), 60)
            print(f"\n[평균 대기 시간] {avg:.2f}분 ({h:02d}:{m:02d}) - 총 {count}명")

        print(f"\n[탑승 포기 고객 수] {self.abandoned_customers}명")

        # 실제 시뮬 누적값 출력
        sim_total_distance = sum(b.total_distance for b in self.buses)  # km
        sim_total_minutes  = int(sum(b.total_travel_minutes for b in self.buses))  # 분
        print(f"총 누적 거리(시뮬): {sim_total_distance:.2f} km")
        print(f"총 누적 시간(시뮬): {sim_total_minutes}분")
        print(f"총 예상 비용(시뮬): {calculate_cost(sim_total_distance):,}원")

        return total_route_summury


if __name__ == "__main__":
    sim = Simulation(bus_capacity=40, allow_auto_dispatch=False, max_fleet_size=2)
    sim.run()