from collections import deque
# pre computations

# every cell on the board
ALL_CELLS = []
for r in range(9):
    for c in range(9):
        ALL_CELLS.append((r, c))


# maps every cell to its 20 neighbours (20 not 24 because the box overlap with 4 cells. 2 from the row and 2 from the column)
NEIGHBOURS = {}
for cell in ALL_CELLS:
    curr_r, curr_c = cell
    NEIGHBOURS[cell] = []

    # same row
    for col in range(9):
        if col != curr_c:
            NEIGHBOURS[cell].append((curr_r, col))

    # same column
    for row in range(9):
        if row != curr_r:
            NEIGHBOURS[cell].append((row, curr_c))

    # same box
    box_r = curr_r // 3 * 3
    box_c = curr_c // 3 * 3

    for row in range(box_r, box_r + 3):
        for col in range(box_c, box_c + 3):
            if (row, col) != cell and (row, col) not in NEIGHBOURS[cell]:
                NEIGHBOURS[cell].append((row, col))

# maps every cell to the arcs pointing into it (xk, cell) so ac3 can reuse them all with one extend
ARCS = {}
for cell in ALL_CELLS:
    ARCS[cell] = []
    for xk in NEIGHBOURS[cell]:
        ARCS[cell].append((xk, cell))


# returns the domains dict and the starting queue of ac3
def make_domains(grid):
    domains = {}
    queue = deque()
    for (r, c) in ALL_CELLS:
        if grid[r][c] == 0:
            domains[(r, c)] = set(range(1, 10))
        else:
            domains[(r, c)] = {grid[r][c]}
            for xk in NEIGHBOURS[(r, c)]:
                queue.append((xk, (r, c)))

    return domains, queue


def copy_domains(domains):
    return {cell: set(values) for cell, values in domains.items()}


class Game:
    def __init__(self):

        self.grid = []
        for _ in range(9):
            self.grid.append([0] * 9)

        self.givens = set()
        self.filled = 0
        self.rows = [{} for _ in range(9)]
        self.cols = [{} for _ in range(9)]
        self.boxes = [{} for _ in range(9)]

    def get_duplicate(self, cell, value):
        r, c = cell
        box = r // 3 * 3 + c // 3

        if value in self.rows[r]:
            return self.rows[r][value]
        elif value in self.cols[c]:
            return self.cols[c][value]
        elif value in self.boxes[box]:
            return self.boxes[box][value]
        
        return None

    def place_number(self, cell, value):
        if cell in self.givens:
            return None     #can't remove given cell
        if value not in range(1, 10):
            return None     #value must be from 1 to 9

        r, c = cell
        if self.grid[r][c] != 0:
            return None     #can't place number into a already filled  cell

        duplicate_cell = self.get_duplicate(cell, value)

        if duplicate_cell is None:
            box = r // 3 * 3 + c // 3

            self.grid[r][c] = value
            self.rows[r][value] = cell
            self.cols[c][value] = cell
            self.boxes[box][value] = cell
            self.filled += 1
        else:
            return None     #there will be duplicate so can't be placed

        return cell


    def remove_number(self, cell):
        if cell in self.givens:
            return None     #can't remove given cell

        r, c = cell
        value = self.grid[r][c]
        if value == 0:
            return None     #already empty

        box = r // 3 * 3 + c // 3

        self.grid[r][c] = 0
        del self.rows[r][value]
        del self.cols[c][value]
        del self.boxes[box][value]
        self.filled -= 1

        return cell

    def validate_human_input(self, cell, value):
        r, c = cell
        old_value = self.grid[r][c]
        if old_value != 0:
            self.remove_number(cell)    # the user is editing a filled cell

        if self.place_number(cell, value) is None:
            if old_value != 0:
                self.place_number(cell, old_value)   # rejected so restore the old number
            return None

        return True
    
    def check_finished(self):
        return self.filled == 81
