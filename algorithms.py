import random
from collections import deque
from game import Game, ALL_CELLS, NEIGHBOURS, ARCS, make_domains, copy_domains

MRV = True
LCV = True

def revise(domains, xi, xj):
    removed = False

    if len(domains[xj]) == 1:
        one_value = list(domains[xj])[0]
        
        if one_value in domains[xi]:
            domains[xi].remove(one_value)
            removed = True

    return removed


def ac3(domains, queue):
    while queue:
        xi, xj = queue.popleft()

        if revise(domains, xi, xj):
            if len(domains[xi]) == 0:
                return False

            queue.extend(ARCS[xi])

    return True


def select_unassigned_variable(domains):
    if not MRV:
        for cell in ALL_CELLS:
            if len(domains[cell]) > 1:
                return cell
        return None
   
    best_cell = None
    best_size = 10
    for cell in ALL_CELLS:
        size = len(domains[cell])
        if size > 1 and size < best_size:   #if domain of cell = 1 then it's already solved
            best_cell = cell
            best_size = size

    return best_cell


def order_domain_values(domains, cell, randomize=False):
    if randomize:
        values = list(domains[cell])
        random.shuffle(values)
        return values

    if not LCV:
        return sorted(domains[cell])
    
    values = []
    for value in domains[cell]:
        removed = 0

        for xk in NEIGHBOURS[cell]:
            if value in domains[xk]:
                removed += 1

        values.append((removed, value))

    values.sort()
    return [value for _, value in values]


def backtrack(domains, randomize=False):
    cell = select_unassigned_variable(domains)

    if cell is None:
        return domains

    for value in order_domain_values(domains, cell, randomize):
        new_domains = copy_domains(domains)
        new_domains[cell] = {value}

        queue = deque(ARCS[cell])

        if ac3(new_domains, queue): 
            result = backtrack(new_domains, randomize)

            if result is not None:
                return result

    return None


def solve(grid, randomize=False):
    domains, queue = make_domains(grid)

    if not ac3(domains, queue):
        return None

    result = backtrack(domains, randomize)
    if result is None:
        return None

    solved = []
    for r in range(9):
        row = []
        for c in range(9):
            row.append(list(result[(r, c)])[0])
        solved.append(row)
    return solved


def is_solvable(grid):
    if solve(grid):
        return True
    else:
        return False


def generate_grid():
    game = Game()

    grid = solve(game.grid, randomize=True)

    clues = 81
    for r, c in random.sample(ALL_CELLS, 81):
        if clues == 17:
            break

        old_value = grid[r][c]
        unique = True   # the puzzle was unique before this removal so any other solution must put a different number in this cell

        for other_v in range(1, 10):
            if other_v != old_value:
                grid[r][c] = other_v
                if solve(grid) is not None:
                    unique = False
                    break

        if unique:
            grid[r][c] = 0
            clues -= 1
        else:
            grid[r][c] = old_value

    for r, c in ALL_CELLS:
        if grid[r][c] != 0:
            game.place_number((r, c), grid[r][c])
            game.givens.add((r, c))

    return game
