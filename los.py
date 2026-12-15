"""視線判定：用 Bresenham 直線演算法檢查兩格之間有沒有牆（弓箭手決定能不能射擊）。"""


def bresenham(x0, y0, x1, y1):
    """回傳從 (x0,y0) 到 (x1,y1) 直線經過的所有格子（含兩端）。"""
    points = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        points.append((x0, y0))
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy
    return points


def has_line_of_sight(dmap, a, b):
    """a、b 為格子座標；中間沒有牆、門、木箱就算看得到。"""
    for x, y in bresenham(a[0], a[1], b[0], b[1])[1:-1]:
        if dmap.is_opaque(x, y):
            return False
    return True
