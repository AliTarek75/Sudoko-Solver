import random
from collections import deque
from game import Game, ALL_CELLS, NEIGHBOURS, ARCS, make_domains, copy_domains

# Global feature flags
MRV = True  # Minimum Remaining Values heuristic for variable selection
LCV = True  # Least Constraining Value heuristic for value ordering

def revise(domains, xi, xj, trace=None):
    removed = False

    # if xj has more than one value, then the arc (xi, xj) will not decrease any domain
    # since no one value in xi domain can equal two or more values in xj domain at the same time
    if len(domains[xj]) == 1:
        one_value = list(domains[xj])[0]

        if one_value in domains[xi]:
            domains[xi].remove(one_value)
            removed = True

            if trace is not None:
                trace.append(("prune", xi, one_value))

    return removed


def ac3(domains, queue, trace=None):
    while queue:
        xi, xj = queue.popleft()

        if revise(domains, xi, xj, trace):
            # constraint propagation failed on this path (no solution)
            if len(domains[xi]) == 0:
                if trace is not None:
                    trace.append(("wipeout", xi, None))
                return False

            # the arcs are only useful if the the domain narrows down to a single value
            # instead of pushing the 20 arcs then revise() skipping all of them
            if len(domains[xi]) == 1:
                queue.extend(ARCS[xi])

    return True


def select_unassigned_variable(domains):

    # linear search if MRV is turned off
    if not MRV:
        for cell in ALL_CELLS:
            if len(domains[cell]) > 1:
                return cell
        return None

    # MRV picks the unassigned cell (domain size > 1) with the fewest remaining valid choices
    best_cell = None
    best_size = 10
    for cell in ALL_CELLS:
        size = len(domains[cell])
        if size > 1 and size < best_size:   # If domain of cell = 1 then it's already solved
            best_cell = cell
            best_size = size

    return best_cell


def order_domain_values(domains, cell, randomize=False):

    # randomization is used during grid generation
    if randomize:
        values = list(domains[cell])
        random.shuffle(values)
        return values

    if not LCV:
        return sorted(domains[cell])

    # LCV ranks values based on how few choices they eliminate in neighbor domains
    values = []
    for value in domains[cell]:
        removed = 0

        for xk in NEIGHBOURS[cell]:
            if value in domains[xk]:
                removed += 1

        values.append((removed, value))

    # sort ascending by the removed amount and then return only the values in the sorted array (thus the values are sorted by LCV)
    values.sort()
    return [value for _, value in values]


def backtrack(domains, randomize=False, trace=None):
    cell = select_unassigned_variable(domains)

    # base case all cells assigned
    if cell is None:
        return domains

    for value in order_domain_values(domains, cell, randomize):
        if trace is not None:
            trace.append(("assign", cell, value))

        new_domains = copy_domains(domains)
        new_domains[cell] = {value}

        # The assigned cell is the only cell that can affect other domains (since any other pair was already evaluated)
        # so the AC-3 queue starts with only the arcs pointing to the assigned cell
        queue = deque(ARCS[cell])

        if ac3(new_domains, queue, trace):
            result = backtrack(new_domains, randomize, trace)

            if result is not None:
                return result

        if trace is not None:
            trace.append(("backtrack", cell, value))

    return None


def solve(grid, randomize=False, trace=None):
    domains, queue = make_domains(grid)

    # initial AC-3 propagation on fixed givens before backtracking
    if not ac3(domains, queue, trace):
        return None

    if trace is not None:
        trace.append(("ac3_done", None, None))

    result = backtrack(domains, randomize, trace)
    if result is None:
        return None

    # reconstruct 2D array representation from final domains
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

    # first, solve an empty board with randomized domain ordering to get a valid solution
    grid = solve(game.grid, randomize=True)

    clues = 81

    # second, remove numbers while making sure only one unique solution exists
    for r, c in random.sample(ALL_CELLS, 81):

        old_value = grid[r][c]
        unique = True   # the puzzle was unique before this removal so any other solution must put a different number in this cell

        # try solving by placing every other number (1-9 excluding old_value), if it is solved, then it's not unique
        for other_v in range(1, 10):
            if other_v != old_value:
                grid[r][c] = other_v
                if solve(grid) is not None:
                    unique = False
                    break

        # only keep the cell empty if removing the value didn't produces a second solution
        if unique:
            grid[r][c] = 0
            clues -= 1
        else:
            grid[r][c] = old_value

    # apply the grid to the game object
    for r, c in ALL_CELLS:
        if grid[r][c] != 0:
            game.place_number((r, c), grid[r][c])
            game.givens.add((r, c))

    return game
