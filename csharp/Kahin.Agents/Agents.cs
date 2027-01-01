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

    /// <summary>
    /// The board an agent simulates on. It is reused for every simulation, so searching does not
    /// allocate; the state given to the agent is never changed.
    /// </summary>
    sealed class Simulation
    {
        readonly MoveResult result = new MoveResult();

        public GameState State { get; private set; }

        /// <summary>Copies the state and re-seeds the copy's generator.</summary>
        public void Start(GameState from, ulong seed)
        {
            if (State == null || !State.SameShape(from)) State = from.Clone();
            else State.CopyFrom(from);
            State.Rng.State = seed;
        }

        /// <summary>The result is overwritten by the next call.</summary>
        public MoveResult Play(Move move)
        {
            State.ApplyMove(move.A, move.B, result);
            return result;
        }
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
        readonly Simulation sim = new Simulation();
        readonly List<Move> moves = new List<Move>();
        readonly List<Move> bestMoves = new List<Move>();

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
            state.GetValidMoves(moves);
            ulong detSeed = rng.NextU64();
            int[] before = state.GoalProgress();
            long best = long.MinValue;
            bestMoves.Clear();
            foreach (Move candidate in moves)
            {
                sim.Start(state, detSeed);
                MoveResult res = sim.Play(candidate);
                long s = Score(state.Goals, before, sim.State, res);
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
            public Node FirstChild;
            public Node NextSibling;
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
        readonly Simulation sim = new Simulation();
        readonly List<Move> rootMoves = new List<Move>();
        readonly List<Move> moves = new List<Move>();
        readonly List<Move> untried = new List<Move>();
        Node[] childOf = new Node[0]; // the current node's child per move, by Slot; empty between uses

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

        /// <summary>A cell starts at most two moves: to the right and down.</summary>
        static int Slot(Move move)
        {
            return 2 * move.A + (move.B == move.A + 1 ? 0 : 1);
        }

        void SetChildren(Node node, bool clear)
        {
            for (Node c = node.FirstChild; c != null; c = c.NextSibling) childOf[Slot(c.Move)] = clear ? null : c;
        }

        public Move ChooseMove(GameState state)
        {
            state.GetValidMoves(rootMoves);
            if (rootMoves.Count == 1) return rootMoves[0];
            if (childOf.Length < 2 * state.N) childOf = new Node[2 * state.N];
            var root = new Node(default(Move), null);
            for (int it = 0; it < iterations; it++)
            {
                sim.Start(state, rng.NextU64());
                GameState board = sim.State;
                Node node = root;
                while (board.Status == GameStatus.Playing)
                {
                    List<Move> avail = rootMoves;
                    if (node != root)
                    {
                        avail = moves;
                        board.GetValidMoves(avail);
                    }
                    SetChildren(node, false);
                    untried.Clear();
                    foreach (Move mv in avail)
                    {
                        if (childOf[Slot(mv)] == null) untried.Add(mv);
                    }
                    Node next = null;
                    bool expand = untried.Count > 0;
                    if (expand)
                    {
                        next = new Node(untried[rng.NextInt(untried.Count)], node);
                    }
                    else
                    {
                        double logN = Math.Log(node.Visits);
                        double bestValue = -1.0;
                        foreach (Move mv in avail)
                        {
                            Node ch = childOf[Slot(mv)];
                            double v = ch.Total / ch.Visits + exploration * Math.Sqrt(logN / ch.Visits);
                            if (v > bestValue)
                            {
                                bestValue = v;
                                next = ch;
                            }
                        }
                    }
                    SetChildren(node, true);
                    if (expand)
                    {
                        next.NextSibling = node.FirstChild;
                        node.FirstChild = next;
                    }
                    sim.Play(next.Move);
                    node = next;
                    if (expand) break;
                }
                for (int depth = 0; board.Status == GameStatus.Playing && depth < rolloutDepth; depth++)
                {
                    board.GetValidMoves(moves);
                    sim.Play(moves[rng.NextInt(moves.Count)]);
                }
                double reward = RolloutReward(board, state.MovesTotal);
                for (Node n = node; n != null; n = n.Parent)
                {
                    n.Visits++;
                    n.Total += reward;
                }
            }
            Node best = null;
            SetChildren(root, false);
            foreach (Move mv in rootMoves)
            {
                Node ch = childOf[Slot(mv)];
                if (ch == null) continue;
                if (best == null || ch.Visits > best.Visits || (ch.Visits == best.Visits && ch.Total > best.Total)) best = ch;
            }
            SetChildren(root, true);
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
