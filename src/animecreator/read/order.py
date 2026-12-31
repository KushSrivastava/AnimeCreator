"""Reading order: cut into rows where nothing is in the way, then into columns, and so on inside each part."""

SLACK = 0.08                                            # neighbours may reach this far over the cut, as a part of the smaller one


def _groups(boxes: list, among: list[int], low: int, high: int) -> list[list[int]]:
    """Parts that lie one behind the other along one axis. One group means: no cut is possible here."""
    groups, reach = [], None
    for i in sorted(among, key=lambda i: (boxes[i][low], boxes[i][high])):
        start, end = boxes[i][low], boxes[i][high]
        smaller = min(end - start, min((boxes[j][high] - boxes[j][low] for j in groups[-1]), default=0)) if groups else 0
        if reach is not None and start < reach - SLACK * smaller:
            groups[-1].append(i)
            reach = max(reach, end)
        else:
            groups.append([i])
            reach = end
    return groups


def sort(boxes: list, direction: str) -> list[int]:
    """The numbers of the boxes (x0, y0, x1, y1) in reading order. `direction` is ltr, rtl or strip."""
    def cut(among: list[int]) -> list[int]:
        if len(among) < 2:
            return among
        rows = _groups(boxes, among, 1, 3)
        if len(rows) > 1:
            return [i for row in rows for i in cut(row)]
        columns = _groups(boxes, among, 0, 2)
        if len(columns) > 1:
            return [i for column in (reversed(columns) if direction == "rtl" else columns) for i in cut(column)]
        side = -1 if direction == "rtl" else 1          # they lie across each other: from the top, then along the line
        return sorted(among, key=lambda i: (boxes[i][1] + boxes[i][3], side * (boxes[i][0] + boxes[i][2])))
    return cut(list(range(len(boxes))))
