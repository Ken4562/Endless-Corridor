"""尋路演算法：BFS 與 A*。

兩個函式介面相同：
    path, explored = algo(start, goal, passable)
- start, goal：(x, y)
- passable(x, y) -> bool：該格能否通過（goal 一律視為可通過，因為目標通常站著玩家）
- 回傳 path：不含起點、含終點的座標串列；找不到路徑時為 []
- 回傳 explored：展開（從佇列取出）的節點數，用來比較兩種演算法的效率
"""
import heapq
from collections import deque

DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1)]  # 四方向移動


def _reconstruct(came_from, start, goal):
    path = []
    node = goal
    while node != start:
        path.append(node)
        node = came_from[node]
    path.reverse()
    return path


def bfs(start, goal, passable):
    """廣度優先搜尋：一層一層往外擴散，保證找到最短路徑，但會展開很多格。"""
    if start == goal:
        return [], 0
    queue = deque([start])
    came_from = {start: None}
    explored = 0
    while queue:
        cur = queue.popleft()
        explored += 1
        if cur == goal:
            return _reconstruct(came_from, start, goal), explored
        for dx, dy in DIRS:
            nxt = (cur[0] + dx, cur[1] + dy)
            if nxt in came_from:
                continue
            if nxt != goal and not passable(*nxt):
                continue
            came_from[nxt] = cur
            queue.append(nxt)
    return [], explored


def manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def astar(start, goal, passable):
    """A* 搜尋：f = g（已走距離）+ h（曼哈頓距離估計），優先展開最有希望的格子。"""
    if start == goal:
        return [], 0
    counter = 0  # 讓 heap 在 f、h 相同時仍可比較
    open_heap = [(manhattan(start, goal), manhattan(start, goal), counter, start)]
    g_cost = {start: 0}
    came_from = {start: None}
    closed = set()
    explored = 0
    while open_heap:
        _, _, _, cur = heapq.heappop(open_heap)
        if cur in closed:
            continue
        closed.add(cur)
        explored += 1
        if cur == goal:
            return _reconstruct(came_from, start, goal), explored
        for dx, dy in DIRS:
            nxt = (cur[0] + dx, cur[1] + dy)
            if nxt in closed:
                continue
            if nxt != goal and not passable(*nxt):
                continue
            new_g = g_cost[cur] + 1
            if new_g < g_cost.get(nxt, float("inf")):
                g_cost[nxt] = new_g
                came_from[nxt] = cur
                h = manhattan(nxt, goal)
                counter += 1
                heapq.heappush(open_heap, (new_g + h, h, counter, nxt))
    return [], explored


ALGORITHMS = {"bfs": bfs, "astar": astar}
