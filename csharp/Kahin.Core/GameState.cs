using System;
using System.Collections.Generic;
using System.Text;

namespace Kahin.Core
{
    /// <summary>
    /// A level in progress: board, goals, counters and the random generator.
    /// The rules live in GameState.Resolve.cs and follow docs/RULES.md; python/kahin/core.py
    /// is the reference implementation with the same method names in snake_case. The scans
    /// for valid moves and matches, where agents spend most of their time, are in GameState.Scan.cs.
    ///
    /// Invariant: Colors[i] &gt;= 0 exactly when cell i holds a tile that is not a color bomb,
    /// so Colors[i] is also the cell's match color.
    /// </summary>
    public sealed partial class GameState
    {
        public const int MaxColors = 6;
        public const int MaxShuffleAttempts = 100;
        public const int MaxWavesPerMove = 1000;
        const string SpecialChars = "-hvb";

        public readonly int Width;
        public readonly int Height;
        public readonly int N;
        public readonly int NumColors;

        public Rng Rng;
        public CellKind[] Kinds;
        public int[] Colors;
        public SpecialKind[] Specials;
        public int[] Hp;
        public int[] Ice;
        public Goal[] Goals = new Goal[0];

        public int MovesTotal;
        public int MovesLeft;
        public int MovesUsed;
        public GameStatus Status = GameStatus.Playing;

        // goal counters
        public int[] Cleared = new int[MaxColors];
        public int BoxesDestroyed;
        public int StonesDestroyed;
        public int IceCleared;

        // statistics
        public int TotalWaves;
        public int TotalTilesCleared;
        public int TotalSpecialsCreated;
        public int TotalSpecialsTriggered;
        public int Shuffles;

        /// <summary>Optional callback after every wave (not copied by Clone or CopyFrom).</summary>
        public Action<WaveEvent> WaveListener;

        Work work; // made on first use, never copied: see GameState.Resolve.cs

        public GameState(int width, int height, int numColors, Rng rng)
        {
            Width = width;
            Height = height;
            N = width * height;
            NumColors = numColors;
            Rng = rng;
            Kinds = new CellKind[N];
            Colors = new int[N];
            for (int i = 0; i < N; i++) Colors[i] = -1;
            Specials = new SpecialKind[N];
            Hp = new int[N];
            Ice = new int[N];
        }

        public GameState Clone()
        {
            var copy = new GameState(Width, Height, NumColors, new Rng(0));
            copy.CopyFrom(this);
            return copy;
        }

        /// <summary>
        /// Makes this state an independent copy of another one of the same size. Like Clone, but it
        /// reuses this state's arrays: an agent can run all its simulations on one state.
        /// </summary>
        public void CopyFrom(GameState o)
        {
            if (!SameShape(o)) throw new ArgumentException("the boards differ in size or number of colors");
            Rng.State = o.Rng.State;
            Array.Copy(o.Kinds, Kinds, N);
            Array.Copy(o.Colors, Colors, N);
            Array.Copy(o.Specials, Specials, N);
            Array.Copy(o.Hp, Hp, N);
            Array.Copy(o.Ice, Ice, N);
            Goals = o.Goals; // never changes after setup
            MovesTotal = o.MovesTotal;
            MovesLeft = o.MovesLeft;
            MovesUsed = o.MovesUsed;
            Status = o.Status;
            Array.Copy(o.Cleared, Cleared, MaxColors);
            BoxesDestroyed = o.BoxesDestroyed;
            StonesDestroyed = o.StonesDestroyed;
            IceCleared = o.IceCleared;
            TotalWaves = o.TotalWaves;
            TotalTilesCleared = o.TotalTilesCleared;
            TotalSpecialsCreated = o.TotalSpecialsCreated;
            TotalSpecialsTriggered = o.TotalSpecialsTriggered;
            Shuffles = o.Shuffles;
        }

        /// <summary>True when CopyFrom(o) is possible.</summary>
        public bool SameShape(GameState o)
        {
            return Width == o.Width && Height == o.Height && NumColors == o.NumColors;
        }

        // ------------------------------------------------------------------ setup

        public static GameState FromLevel(LevelData level, ulong seed)
        {
            level.Validate();
            var st = new GameState(level.width, level.height, level.colors, new Rng(seed));
            st.MovesTotal = level.moves;
            st.MovesLeft = level.moves;
            int w = level.width;
            for (int y = 0; y < level.height; y++)
            {
                string row = level.grid[y];
                for (int x = 0; x < w; x++)
                {
                    int i = y * w + x;
                    char ch = row[x];
                    if (ch == '#')
                    {
                        st.Kinds[i] = CellKind.Void;
                    }
                    else if (ch == 'B')
                    {
                        st.Kinds[i] = CellKind.Box;
                        st.Hp[i] = 1;
                    }
                    else if (ch == 'S')
                    {
                        st.Kinds[i] = CellKind.Stone;
                        st.Hp[i] = 2;
                    }
                    else
                    {
                        st.Kinds[i] = CellKind.Tile;
                        st.Ice[i] = ch == '.' ? 0 : (ch == 'I' ? 1 : 2);
                    }
                }
            }
            var positions = new List<int>();
            for (int i = 0; i < st.N; i++)
            {
                if (st.Kinds[i] == CellKind.Tile) positions.Add(i);
            }
            st.FillNoMatch(positions);
            st.ResolveGoals(level.goals);
            st.EnsurePlayable();
            return st;
        }

        /// <summary>Builds a state from a snapshot string (docs/RULES.md §10). Used by tests and tools.</summary>
        public static GameState FromSnapshot(string snapshot, int numColors, ulong seed, int movesLeft, IList<GoalData> goals)
        {
            string[] rows = snapshot.Split('/');
            int h = rows.Length;
            int w = rows[0].Split(',').Length;
            var st = new GameState(w, h, numColors, new Rng(seed));
            st.MovesTotal = movesLeft;
            st.MovesLeft = movesLeft;
            for (int y = 0; y < h; y++)
            {
                string[] cells = rows[y].Split(',');
                if (cells.Length != w) throw new FormatException("snapshot rows differ in length");
                for (int x = 0; x < w; x++)
                {
                    string tok = cells[x];
                    if (tok.Length != 3 || tok[2] < '0' || tok[2] > '2')
                        throw new FormatException("bad snapshot cell '" + tok + "'");
                    int i = y * w + x;
                    st.Ice[i] = tok[2] - '0';
                    char c0 = tok[0];
                    char c1 = tok[1];
                    if (c0 == '#')
                    {
                        st.Kinds[i] = CellKind.Void;
                    }
                    else if (c0 == '.')
                    {
                        st.Kinds[i] = CellKind.Empty;
                    }
                    else if ((c0 == 'B' || c0 == 'S') && c1 >= '0' && c1 <= '9')
                    {
                        st.Kinds[i] = c0 == 'B' ? CellKind.Box : CellKind.Stone;
                        st.Hp[i] = c1 - '0';
                    }
                    else if (c0 == '*')
                    {
                        st.Kinds[i] = CellKind.Tile;
                        st.Specials[i] = SpecialKind.ColorBomb;
                    }
                    else if (c0 >= '0' && c0 <= '9' && SpecialChars.IndexOf(c1) >= 0)
                    {
                        int color = c0 - '0';
                        if (color >= numColors) throw new FormatException("color " + color + " out of range");
                        st.Kinds[i] = CellKind.Tile;
                        st.Colors[i] = color;
                        st.Specials[i] = (SpecialKind)SpecialChars.IndexOf(c1);
                    }
                    else
                    {
                        throw new FormatException("bad snapshot cell '" + tok + "'");
                    }
                }
            }
            st.ResolveGoals(goals);
            return st;
        }

        void ResolveGoals(IList<GoalData> specs)
        {
            var list = new List<Goal>();
            foreach (GoalData g in specs)
            {
                GoalType type = Goal.ParseType(g.type);
                int target;
                if (type == GoalType.Color) target = g.count;
                else if (g.count != 0) target = g.count;
                else target = CountFor(type);
                if (target <= 0) throw new ArgumentException("goal " + g.type + " has nothing to collect");
                list.Add(new Goal(type, g.color, target));
            }
            Goals = list.ToArray();
        }

        int CountFor(GoalType type)
        {
            int n = 0;
            for (int i = 0; i < N; i++)
            {
                if (type == GoalType.Box && Kinds[i] == CellKind.Box) n++;
                else if (type == GoalType.Stone && Kinds[i] == CellKind.Stone) n++;
                else if (type == GoalType.Ice && Ice[i] > 0) n++;
            }
            return n;
        }

        // ------------------------------------------------------------------ goals

        public int Progress(int goalIndex)
        {
            Goal g = Goals[goalIndex];
            switch (g.Type)
            {
                case GoalType.Color: return Cleared[g.Color];
                case GoalType.Box: return BoxesDestroyed;
                case GoalType.Stone: return StonesDestroyed;
                default: return IceCleared;
            }
        }

        public int[] GoalProgress()
        {
            var p = new int[Goals.Length];
            for (int k = 0; k < Goals.Length; k++) p[k] = Progress(k);
            return p;
        }

        public bool GoalsDone()
        {
            for (int k = 0; k < Goals.Length; k++)
            {
                if (Progress(k) < Goals[k].Target) return false;
            }
            return true;
        }

        /// <summary>Mean over goals of min(progress, target) / target, in [0, 1].</summary>
        public double ProgressFraction()
        {
            double total = 0.0;
            for (int k = 0; k < Goals.Length; k++)
            {
                total += Math.Min(Progress(k), Goals[k].Target) / (double)Goals[k].Target;
            }
            return total / Goals.Length;
        }

        // ------------------------------------------------------------------ moves

        public List<Move> GetValidMoves()
        {
            var list = new List<Move>();
            GetValidMoves(list);
            return list;
        }

        /// <summary>Fills output with the valid moves in the order of docs/RULES.md §5.</summary>
        public void GetValidMoves(List<Move> output)
        {
            output.Clear();
            if (CanPack)
            {
                PackRows(Buffers);
                ScanMoves(Buffers, output);
                return;
            }
            for (int i = 0; i < N; i++)
            {
                if (Kinds[i] != CellKind.Tile) continue;
                if (i % Width != Width - 1 && ValidPair(i, i + 1)) output.Add(new Move(i, i + 1));
                if (i + Width < N && ValidPair(i, i + Width)) output.Add(new Move(i, i + Width));
            }
        }

        public bool HasValidMove()
        {
            if (CanPack)
            {
                PackRows(Buffers);
                return ScanMoves(Buffers, null);
            }
            for (int i = 0; i < N; i++)
            {
                if (Kinds[i] != CellKind.Tile) continue;
                if (i % Width != Width - 1 && ValidPair(i, i + 1)) return true;
                if (i + Width < N && ValidPair(i, i + Width)) return true;
            }
            return false;
        }

        public bool IsValidMove(int a, int b)
        {
            if (a > b)
            {
                int t = a;
                a = b;
                b = t;
            }
            if (a < 0 || b >= N) return false;
            bool adjacent = (b == a + 1 && a % Width != Width - 1) || b == a + Width;
            return adjacent && ValidPair(a, b);
        }

        bool ValidPair(int a, int b)
        {
            if (Kinds[a] != CellKind.Tile || Kinds[b] != CellKind.Tile) return false;
            if (Specials[a] != SpecialKind.None || Specials[b] != SpecialKind.None) return true;
            int ca = Colors[a];
            int cb = Colors[b];
            if (ca == cb) return false;
            Colors[a] = cb;
            Colors[b] = ca;
            bool ok = LineAt(a) || LineAt(b);
            Colors[a] = ca;
            Colors[b] = cb;
            return ok;
        }

        bool LineAt(int i)
        {
            int c = Colors[i];
            if (c < 0) return false;
            int w = Width;
            int x = i % w;
            int cnt = 1;
            int j = i - 1;
            int xx = x - 1;
            while (xx >= 0 && Colors[j] == c)
            {
                cnt++;
                j--;
                xx--;
            }
            j = i + 1;
            xx = x + 1;
            while (xx < w && Colors[j] == c)
            {
                cnt++;
                j++;
                xx++;
            }
            if (cnt >= 3) return true;
            cnt = 1;
            j = i - w;
            while (j >= 0 && Colors[j] == c)
            {
                cnt++;
                j -= w;
            }
            j = i + w;
            while (j < N && Colors[j] == c)
            {
                cnt++;
                j += w;
            }
            return cnt >= 3;
        }

        public bool HasAnyMatch()
        {
            int w = Width;
            for (int i = 0; i < N; i++)
            {
                int c = Colors[i];
                if (c < 0) continue;
                if (i % w <= w - 3 && Colors[i + 1] == c && Colors[i + 2] == c) return true;
                if (i + 2 * w < N && Colors[i + w] == c && Colors[i + 2 * w] == c) return true;
            }
            return false;
        }

        public MoveResult ApplyMove(Move move)
        {
            return ApplyMove(move.A, move.B);
        }

        public MoveResult ApplyMove(int a, int b)
        {
            var res = new MoveResult();
            ApplyMove(a, b, res);
            return res;
        }

        /// <summary>The same move, but the outcome goes into the caller's res (cleared first), so
        /// that simulations allocate nothing.</summary>
        public void ApplyMove(int a, int b, MoveResult res)
        {
            if (Status != GameStatus.Playing) throw new InvalidOperationException("the level is over");
            if (a > b)
            {
                int t = a;
                a = b;
                b = t;
            }
            if (!IsValidMove(a, b)) throw new ArgumentException("invalid move (" + a + ", " + b + ")");
            res.Clear();
            MovesLeft--;
            MovesUsed++;
            Work k = Buffers;
            if (Specials[a] != SpecialKind.None || Specials[b] != SpecialKind.None)
            {
                Activation(k, a, b, res);
                Cascade(k, -1, -1, res);
            }
            else
            {
                int t = Colors[a];
                Colors[a] = Colors[b];
                Colors[b] = t;
                Cascade(k, a, b, res);
            }
            TotalWaves += res.Waves;
            TotalTilesCleared += res.TilesCleared;
            TotalSpecialsCreated += res.SpecialsCreated;
            TotalSpecialsTriggered += res.SpecialsTriggered;
            if (GoalsDone()) Status = GameStatus.Won;
            else if (MovesLeft <= 0) Status = GameStatus.Lost;
            else if (!CanPack || !ScanMoves(k, null)) EnsurePlayable(); // the rows are still packed from the last FindGroups
        }

        // ------------------------------------------------------------- snapshots

        public string Snapshot()
        {
            var sb = new StringBuilder(N * 4);
            for (int y = 0; y < Height; y++)
            {
                if (y > 0) sb.Append('/');
                for (int x = 0; x < Width; x++)
                {
                    if (x > 0) sb.Append(',');
                    int i = y * Width + x;
                    switch (Kinds[i])
                    {
                        case CellKind.Void:
                            sb.Append("##");
                            break;
                        case CellKind.Empty:
                            sb.Append("..");
                            break;
                        case CellKind.Box:
                            sb.Append('B').Append((char)('0' + Hp[i]));
                            break;
                        case CellKind.Stone:
                            sb.Append('S').Append((char)('0' + Hp[i]));
                            break;
                        default:
                            if (Specials[i] == SpecialKind.ColorBomb) sb.Append("**");
                            else sb.Append((char)('0' + Colors[i])).Append(SpecialChars[(int)Specials[i]]);
                            break;
                    }
                    sb.Append((char)('0' + Ice[i]));
                }
            }
            return sb.ToString();
        }

        /// <summary>All integer counters compared by the golden tests (same order as Python).</summary>
        public int[] Counters()
        {
            var list = new List<int>
            {
                MovesLeft, MovesUsed, (int)Status, BoxesDestroyed, StonesDestroyed, IceCleared,
                TotalWaves, TotalTilesCleared, TotalSpecialsCreated, TotalSpecialsTriggered, Shuffles
            };
            list.AddRange(Cleared);
            return list.ToArray();
        }

        public int X(int index)
        {
            return index % Width;
        }

        public int Y(int index)
        {
            return index / Width;
        }

        public int Index(int x, int y)
        {
            return y * Width + x;
        }
    }
}
