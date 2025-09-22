import random
from utils import get_distance_between

# ---------------------------
# Helper Functions
# ---------------------------

def _safe_dist(a, b):
    d = get_distance_between(a, b)
    try:
        return float(d) if d is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def generate_valid_sequence(pairs):
    seen = set()
    pickups = []
    for p, _ in pairs:
        if p not in seen:
            pickups.append(p); seen.add(p)
    dropoffs = []
    for _, d in pairs:
        if d not in seen:
            dropoffs.append(d); seen.add(d)
    sequence = pickups.copy()
    remaining = dropoffs.copy()
    random.shuffle(remaining)
    for drop in remaining:
        idx = random.randint(0, len(sequence))
        # 승차 후에 하차가 오도록 보장
        while sequence.index([p for p, d in pairs if d == drop][0]) >= idx:
            idx += 1
        sequence.insert(idx, drop)
    return sequence

# 중복 제거한 경로의 총 거리(안전 합산)
def evaluate_sequence(seq):
    seen = set()
    unique_seq = []
    for stop in seq:
        if stop not in seen:
            unique_seq.append(stop); seen.add(stop)
    total = 0.0
    for i in range(len(unique_seq) - 1):
        total += _safe_dist(unique_seq[i], unique_seq[i+1])
    return total

def initialize_population(pairs, size=50):
    return [generate_valid_sequence(pairs) for _ in range(size)]

def crossover(parent1, parent2):
    if len(parent1) < 3:
        return parent1[:]
    cut = random.randint(1, len(parent1) - 2)
    head = parent1[:cut]
    tail = [x for x in parent2 if x not in head]
    return head + tail

def mutate(seq, pickup_set):
    import random
    idx1, idx2 = random.sample(range(len(seq)), 2)
    if seq[idx1] not in pickup_set and seq[idx2] not in pickup_set:
        seq[idx1], seq[idx2] = seq[idx2], seq[idx1]
    return seq

# ---------------------------
# Main GA Function
# ---------------------------

def run_ga(pairs, generations=100, pop_size=100, verbose=True, plot=False):
    # 빈 입력 방어
    if not pairs:
        return [], [], 0.0, 0

    population = initialize_population(pairs, pop_size)
    pickup_set = set(p for p, _ in pairs)

    for _ in range(generations):
        # 평가
        scored = [(evaluate_sequence(ind), ind) for ind in population if ind]
        if not scored:
            population = initialize_population(pairs, pop_size)
            scored = [(evaluate_sequence(ind), ind) for ind in population]

        scored.sort(key=lambda x: x[0])
        best_score, best_seq = scored[0]

        # 다음 세대 (elitism)
        next_gen = [best_seq]
        parent_pool = scored[:min(20, len(scored))]
        import random as _r
        while len(next_gen) < pop_size:
            p1, p2 = _r.sample(parent_pool, 2)
            child = crossover(p1[1], p2[1])
            child = mutate(child, pickup_set)
            next_gen.append(child)
        population = next_gen

    # 최종 베스트
    best = min(population, key=evaluate_sequence) if population else []
    # 중복 제거
    dedup, seen = [], set()
    for s in best:
        if s not in seen:
            dedup.append(s); seen.add(s)
    best = dedup

    # 총 거리/시간(분) 계산
    total_distance = 0.0
    total_minutes = 0
    for i in range(len(best) - 1):
        dist = _safe_dist(best[i], best[i+1])
        if dist > 0:
            total_distance += dist
            total_minutes += int(dist * 3)
            if verbose:
                print(f"  {best[i]} -> {best[i+1]} : {dist:.2f} km / {int(dist*3)}분")

    # 차고지 복귀
    if best:
        back = _safe_dist(best[-1], "00_오이도차고지")
        if back > 0:
            total_distance += back
            total_minutes += int(back * 3)
            if verbose:
                print(f"  {best[-1]} -> 00_오이도차고지 : {back:.2f} km / {int(back*3)}분 (복귀)")

    # 마지막 세대 기준 복귀 포함 피트니스(참고용)
    fitness_with_return = []
    for path in population:
        if not path:
            continue
        f = evaluate_sequence(path)
        f += _safe_dist(path[-1], "00_오이도차고지")
        fitness_with_return.append(f)

    if verbose:
        print(f"[GA] 총 이동 거리: {total_distance:.2f} km")
        print(f"[GA] 총 예상 소요 시간: {total_minutes}분")

    return best, fitness_with_return, total_distance, total_minutes
