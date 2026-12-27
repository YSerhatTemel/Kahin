using System;
using System.Collections.Generic;
using System.Globalization;
using Kahin.Core;

namespace Kahin.Agents
{
    /// <summary>
    /// A playtesting agent. Agents never read the game's own generator: every simulation
    /// runs on a clone whose generator is re-seeded from the agent's generator, so refills
    /// are sampled ("determinization") instead of known in advance.
    /// </summary>
    public interface IAgent
    {
        string Name { get; }

        Move ChooseMove(GameState state);
    }

    /// <summary>Picks a valid move uniformly at random. Same choices as the Python version.</summary>
    public sealed class RandomAgent : IAgent
    {
        readonly Rng rng;
        readonly List<Move> buffer = new List<Move>();

        public RandomAgent(ulong seed)
        {
            rng = new Rng(seed);
        }

        public string Name
        {
            get { return "random"; }
        }

        public Move ChooseMove(GameState state)
        {
            state.GetValidMoves(buffer);
            return buffer[rng.NextInt(buffer.Count)];
        }
    }

    /// <summary>
    /// Tries every valid move once on a clone (the same sampled refills for all moves) and
    /// keeps the best by an integer score. Same choices as the Python version.
    /// </summary>
    public sealed class GreedyAgent : IAgent
    {
        readonly Rng rng;

        public GreedyAgent(ulong seed)
        {
            rng = new Rng(seed);
        }

        public string Name
        {
            get { return "greedy"; }
        }

        public Move ChooseMove(GameState state)
        {
            List<Move> moves = state.GetValidMoves();
            ulong detSeed = rng.NextU64();
            int[] before = state.GoalProgress();
            long best = long.MinValue;
            var bestMoves = new List<Move>();
            foreach (Move candidate in moves)
            {
                GameState sim = state.Clone();
                sim.Rng = new Rng(detSeed);
                MoveResult res = sim.ApplyMove(candidate);
                long s = Score(state.Goals, before, sim, res);
                if (s > best)
                {
                    best = s;
                    bestMoves.Clear();
                    bestMoves.Add(candidate);
                }
                else if (s == best)
                {
                    bestMoves.Add(candidate);
                }
            }
            return bestMoves[rng.NextInt(bestMoves.Count)];
        }

        /// <summary>Goal progress gained (per goal, scaled to 10000), a big bonus for winning,
        /// then small tie-breakers. Integer math only, so C# and Python agree exactly.</summary>
        public static long Score(Goal[] goals, int[] before, GameState sim, MoveResult res)
        {
            long score = 0;
            for (int k = 0; k < goals.Length; k++)
            {
                int target = goals[k].Target;
                int p0 = Math.Min(before[k], target);
                int p1 = Math.Min(sim.Progress(k), target);
                score += (long)(p1 - p0) * 10000 / target;
            }
            if (sim.Status == GameStatus.Won) score += 1000000;
            return score + res.SpecialsCreated * 50 + res.TilesCleared;
        }
    }

    /// <summary>
    /// Open-loop UCT with determinized refills. The iteration budget stands in for player
    /// skill (50 / 200 / 1000 in the project plan). Uses floating point, so its choices can
    /// differ slightly from the Python version; it is not part of the golden files.
    /// </summary>
    public sealed class MctsAgent : IAgent
    {
        sealed class Node
        {
            public readonly Move Move;
            public readonly Node Parent;
            public readonly Dictionary<Move, Node> Children = new Dictionary<Move, Node>();
            public int Visits;
            public double Total;

            public Node(Move move, Node parent)
            {
                Move = move;
                Parent = parent;
            }
        }

        readonly Rng rng;
        readonly int iterations;
        readonly int rolloutDepth;
        readonly double exploration;
        readonly string name;

        public MctsAgent(ulong seed, int iterations = 200, int rolloutDepth = 3, double exploration = 0.7)
        {
            if (iterations < 1) throw new ArgumentOutOfRangeException(nameof(iterations));
            rng = new Rng(seed);
            this.iterations = iterations;
            this.rolloutDepth = rolloutDepth;
            this.exploration = exploration;
            name = "mcts" + iterations + (rolloutDepth == 3 ? "" : "d" + rolloutDepth);
        }

        public string Name
        {
            get { return name; }
        }

        public static double RolloutReward(GameState sim, int movesTotal)
        {
            if (sim.Status == GameStatus.Won) return 0.6 + 0.4 * sim.MovesLeft / movesTotal;
            return 0.6 * sim.ProgressFraction();
        }

        public Move ChooseMove(GameState state)
        {
            List<Move> rootMoves = state.GetValidMoves();
            if (rootMoves.Count == 1) return rootMoves[0];
            var root = new Node(default(Move), null);
            var untried = new List<Move>();
            for (int it = 0; it < iterations; it++)
            {
                GameState sim = state.Clone();
                sim.Rng = new Rng(rng.NextU64());
                Node node = root;
                while (sim.Status == GameStatus.Playing)
                {
                    List<Move> avail = node == root ? rootMoves : sim.GetValidMoves();
                    untried.Clear();
                    foreach (Move mv in avail)
                    {
                        if (!node.Children.ContainsKey(mv)) untried.Add(mv);
                    }
                    if (untried.Count > 0)
                    {
                        Move pick = untried[rng.NextInt(untried.Count)];
                        var child = new Node(pick, node);
                        node.Children[pick] = child;
                        sim.ApplyMove(pick);
                        node = child;
                        break;
                    }
                    double logN = Math.Log(node.Visits);
                    double bestValue = -1.0;
                    Node bestChild = null;
                    foreach (Move mv in avail)
                    {
                        Node ch = node.Children[mv];
                        double v = ch.Total / ch.Visits + exploration * Math.Sqrt(logN / ch.Visits);
                        if (v > bestValue)
                        {
                            bestValue = v;
                            bestChild = ch;
                        }
                    }
                    sim.ApplyMove(bestChild.Move);
                    node = bestChild;
                }
                int depth = 0;
                while (sim.Status == GameStatus.Playing && depth < rolloutDepth)
                {
                    List<Move> ms = sim.GetValidMoves();
                    sim.ApplyMove(ms[rng.NextInt(ms.Count)]);
                    depth++;
                }
                double reward = RolloutReward(sim, state.MovesTotal);
                for (Node n = node; n != null; n = n.Parent)
                {
                    n.Visits++;
                    n.Total += reward;
                }
            }
            Node best = null;
            foreach (Move mv in rootMoves)
            {
                Node ch;
                if (!root.Children.TryGetValue(mv, out ch)) continue;
                if (best == null || ch.Visits > best.Visits || (ch.Visits == best.Visits && ch.Total > best.Total)) best = ch;
            }
            return best.Move;
        }
    }

    public static class AgentFactory
    {
        /// <summary>"random", "greedy", "mcts200" or "mcts200d5" (d = rollout depth, default 3).</summary>
        public static IAgent Create(string spec, ulong seed)
        {
            if (spec == "random") return new RandomAgent(seed);
            if (spec == "greedy") return new GreedyAgent(seed);
            if (spec.StartsWith("mcts", StringComparison.Ordinal))
            {
                string body = spec.Substring(4);
                int depth = 3;
                int d = body.IndexOf('d');
                if (d >= 0)
                {
                    depth = int.Parse(body.Substring(d + 1), CultureInfo.InvariantCulture);
                    body = body.Substring(0, d);
                }
                return new MctsAgent(seed, int.Parse(body, CultureInfo.InvariantCulture), depth);
            }
            throw new ArgumentException("unknown agent '" + spec + "'");
        }
    }
}
