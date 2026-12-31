"""Reading order: cut into rows where nothing is in the way, then into columns, and so on inside each part."""

WIDER = 1.6                                             # the middle of a book is so much wider than the usual space between panels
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


def _gaps(boxes: list, among: list[int]) -> list[float]:
    """The spaces between panels, inside rows and columns."""
    for low, high in ((1, 3), (0, 2)):
        groups = _groups(boxes, among, low, high)
        if len(groups) > 1:
            here = [min(boxes[i][low] for i in b) - max(boxes[i][high] for i in a) for a, b in zip(groups, groups[1:])]
            return [gap for gap in here if gap > 0] + [gap for group in groups for gap in _gaps(boxes, group)]
    return []


def _pages(boxes: list, page: tuple | None) -> list[list[int]]:
    """Left and right page of a spread: a wide picture with a gutter in the middle that is wider than the others."""
    everything = list(range(len(boxes)))
    if not page or page[0] < 1.15 * page[1]:
        return [everything]
    columns = _groups(boxes, everything, 0, 2)
    for number in range(1, len(columns)):
        left, right = ([i for column in part for i in column] for part in (columns[:number], columns[number:]))
        a, b = max(boxes[i][2] for i in left), min(boxes[i][0] for i in right)
        others = sorted(_gaps(boxes, left) + _gaps(boxes, right))
        if 0.42 < (a + b) / 2 / page[0] < 0.58 and others and b - a > WIDER * others[len(others) // 2]:
            return [left, right]
    return [everything]


def sort(boxes: list, direction: str, page: tuple | None = None) -> list[int]:
    """The numbers of the boxes (x0, y0, x1, y1) in reading order. `direction` is ltr, rtl or strip; `page` is the size of the whole picture."""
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
    sides = _pages(boxes, page if direction != "strip" else None)
    return [i for side in (reversed(sides) if direction == "rtl" else sides) for i in cut(side)]
