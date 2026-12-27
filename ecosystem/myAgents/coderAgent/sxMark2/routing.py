"""Small exhaustive reference solver. Numbers are fabricated fixture units."""
from itertools import product

# Each pair is (cost units, duration ticks). Both profiles have the same fixture quality.
OPTIONS = {
    "locate": {"economy": (1, 5), "quick": (3, 2)},
    "edit": {"economy": (2, 7), "quick": (5, 3)},
    "inventory": {"economy": (1, 4), "quick": (3, 2)},
}
PROFILES = ("ECO", "BALANCED", "FAST", "AUTO")


def choose(profile, budget, deadline):
    if profile not in PROFILES or budget < 0 or deadline < 1:
        raise ValueError("invalid profile, budget or deadline")
    choices = []
    for names in product(*(OPTIONS[node] for node in OPTIONS)):
        routes = dict(zip(OPTIONS, names))
        specs = {node: OPTIONS[node][name] for node, name in routes.items()}
        cost = sum(c for c, _ in specs.values())
        # locate -> edit -> verify takes one verifier tick. Inventory runs independently.
        duration = max(specs["locate"][1] + specs["edit"][1] + 1, specs["inventory"][1])
        if cost > budget:
            continue
        if profile == "ECO":
            rank = (cost, duration)
        elif profile == "FAST":
            rank = (duration, cost)
        elif profile == "BALANCED":
            rank = (2 * cost + duration, cost, duration)
        else:
            rank = (max(0, duration - deadline), cost, duration)
        choices.append((rank, cost, duration, routes))
    if not choices:
        raise ValueError("no admissible fixture route within budget")
    _, cost, duration, routes = min(choices, key=lambda item: item[0])
    return dict(profile=profile, budget_units=budget, target_ticks=deadline,
                predicted_cost_units=cost, predicted_ticks=duration,
                meets_target=duration <= deadline, routes=routes)
