"""Playtesting agents. Mirrors csharp/Kahin.Agents.

Agents never look at the game's own random generator: every simulation runs on
a clone whose generator is re-seeded from the agent's generator, so refills
are sampled ("determinization") instead of known in advance.

RandomAgent and GreedyAgent make the same choices as their C# versions for the
same seeds (checked by golden/agents.json). MctsAgent uses floating-point
logarithms, so the two languages may differ slightly; it is not part of the
golden files.
"""

import math

from .core import PLAYING, WON
from .rng import Rng


class RandomAgent:
    def __init__(self, seed):
        self.name = "random"
        self.rng = Rng(seed)

    def choose(self, state):
        moves = state.valid_moves()
        return moves[self.rng.next_int(len(moves))]


def greedy_score(goals, before, sim, res):
    """Integer score of one simulated move (the same formula in C#)."""
    after = sim.goal_progress()
    score = 0
    for g, p0, p1 in zip(goals, before, after):
        score += (min(p1, g.target) - min(p0, g.target)) * 10000 // g.target
    if sim.status == WON:
        score += 1000000
    return score + res.specials_created * 50 + res.tiles_cleared


class GreedyAgent:
    """Tries every valid move once (same sampled refills for all) and keeps the best."""

    def __init__(self, seed):
        self.name = "greedy"
        self.rng = Rng(seed)

    def choose(self, state):
        moves = state.valid_moves()
        det_seed = self.rng.next_u64()
        before = state.goal_progress()
        best, best_moves = None, []
        for a, b in moves:
            sim = state.clone()
            sim.rng = Rng(det_seed)
            res = sim.apply_move(a, b)
            s = greedy_score(state.goals, before, sim, res)
            if best is None or s > best:
                best, best_moves = s, [(a, b)]
            elif s == best:
                best_moves.append((a, b))
        return best_moves[self.rng.next_int(len(best_moves))]


class _Node:
    __slots__ = ("move", "parent", "children", "visits", "total")

    def __init__(self, move, parent):
        self.move = move
        self.parent = parent
        self.children = {}
        self.visits = 0
        self.total = 0.0


def rollout_reward(sim, moves_total):
    if sim.status == WON:
        return 0.6 + 0.4 * sim.moves_left / moves_total
    return 0.6 * sim.progress_fraction()


class MctsAgent:
    """Open-loop UCT with determinized refills. The iteration budget stands in for skill."""

    def __init__(self, seed, iterations=200, rollout_depth=3, exploration=0.7):
        self.name = f"mcts{iterations}" + ("" if rollout_depth == 3 else f"d{rollout_depth}")
        self.rng = Rng(seed)
        self.iterations = iterations
        self.rollout_depth = rollout_depth
        self.c = exploration

    def choose(self, state):
        root_moves = state.valid_moves()
        if len(root_moves) == 1:
            return root_moves[0]
        root = _Node(None, None)
        for _ in range(self.iterations):
            sim = state.clone()
            sim.rng = Rng(self.rng.next_u64())
            node = root
            while sim.status == PLAYING:
                avail = root_moves if node is root else sim.valid_moves()
                untried = [m for m in avail if m not in node.children]
                if untried:
                    m = untried[self.rng.next_int(len(untried))]
                    child = _Node(m, node)
                    node.children[m] = child
                    sim.apply_move(*m)
                    node = child
                    break
                log_n = math.log(node.visits)
                best_val, best_child = -1.0, None
                for m in avail:
                    ch = node.children[m]
                    v = ch.total / ch.visits + self.c * math.sqrt(log_n / ch.visits)
                    if v > best_val:
                        best_val, best_child = v, ch
                sim.apply_move(*best_child.move)
                node = best_child
            depth = 0
            while sim.status == PLAYING and depth < self.rollout_depth:
                ms = sim.valid_moves()
                sim.apply_move(*ms[self.rng.next_int(len(ms))])
                depth += 1
            r = rollout_reward(sim, state.moves_total)
            while node is not None:
                node.visits += 1
                node.total += r
                node = node.parent
        best = None
        for m in root_moves:
            ch = root.children.get(m)
            if ch is None:
                continue
            if best is None or ch.visits > best.visits or (ch.visits == best.visits and ch.total > best.total):
                best = ch
        return best.move


def make_agent(spec, seed):
    """'random', 'greedy', 'mcts200' or 'mcts200d5' (d = rollout depth)."""
    if spec == "random":
        return RandomAgent(seed)
    if spec == "greedy":
        return GreedyAgent(seed)
    if spec.startswith("mcts"):
        body = spec[4:]
        depth = 3
        if "d" in body:
            body, d = body.split("d", 1)
            depth = int(d)
        return MctsAgent(seed, iterations=int(body), rollout_depth=depth)
    raise ValueError(f"unknown agent {spec!r}")
