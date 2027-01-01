using System;
using System.Collections.Generic;

namespace Kahin.Core
{
    // Move resolution: matching, specials, hits, gravity, refill, shuffle (docs/RULES.md §4-9).
    public sealed partial class GameState
    {
        /// <summary>Three or more cells of one color next to each other in a row or a column.</summary>
        struct Run
        {
            public bool Horizontal;
            public int Line; // the row of a horizontal run, the column of a vertical one
            public int From; // position of the first cell in that line
            public int Length;
            public int Parent; // union-find over the runs that share a cell
        }

        /// <summary>Runs that share cells. Its cells are GroupCells[First .. First + Count), ascending.</summary>
        struct Group
        {
            public int First;
            public int Count;
            public int Inter; // the smallest cell in both a horizontal and a vertical run, or -1
            public int Color;
            public bool HasH;
            public bool HasV;
            public bool FourHorizontal;
            public int MaxLen;
            public SpecialKind Special; // what it creates, and where
            public int Anchor;
        }

        /// <summary>
        /// Working memory for scans and moves, so that playing allocates nothing. Every state has
        /// its own, so clones can be played on different threads.
        /// </summary>
        sealed class Work
        {
            public readonly ulong[] ColorRows; // see GameState.Scan.cs
            public readonly ulong[] SpecialRows;
            public readonly Run[] Runs;
            public readonly Group[] Groups;
            public readonly int[] GroupCells;
            public readonly bool[] IsHit; // the cells hit in this wave, as marks and as a list
            public readonly int[] Hits;
            public int HitCount;
            public readonly bool[] IsTriggered; // the same for the specials that fire, first in first out
            public readonly int[] Queue;
            public int QueueCount;
            public readonly int[] ColorCounts;

            public Work(int height, int n, int numColors)
            {
                ColorRows = new ulong[height + 5];
                SpecialRows = new ulong[height + 1];
                Runs = new Run[2 * n / 3 + 1]; // a run has at least 3 cells, a cell is in at most 2 runs
                Groups = new Group[n / 3 + 1];
                GroupCells = new int[n];
                IsHit = new bool[n];
                Hits = new int[n];
                IsTriggered = new bool[n];
                Queue = new int[n];
                ColorCounts = new int[numColors];
            }

            public void StartWave()
            {
                Array.Clear(IsHit, 0, IsHit.Length);
                Array.Clear(IsTriggered, 0, IsTriggered.Length);
                HitCount = 0;
                QueueCount = 0;
            }
        }

        Work Buffers
        {
            get { return work ?? (work = new Work(Height, N, NumColors)); }
        }

        void Cascade(Work k, int swapA, int swapB, MoveResult res)
        {
            while (true)
            {
                int groups = FindGroups(k);
                if (groups == 0) return;
                Wave(k, groups, swapA, swapB, res);
                swapA = -1; // the swapped cells only count in the first wave
                swapB = -1;
                if (res.Waves > MaxWavesPerMove) throw new InvalidOperationException("cascade did not settle");
            }
        }

        /// <summary>Fills k.Groups, ordered by their smallest cell, and returns how many there are.</summary>
        int FindGroups(Work k)
        {
            int w = Width;
            int h = Height;
            bool packed = CanPack;
            int rowsWithRun = 0;
            ulong columnsWithRun = 0;
            if (packed)
            {
                PackRows(k);
                if (!ScanRuns(k, out rowsWithRun, out columnsWithRun)) return 0; // every cascade ends here
            }
            Run[] runs = k.Runs;
            int runCount = 0;
            for (int y = 0; y < h; y++)
            {
                if (!packed || (rowsWithRun >> y & 1) != 0) runCount = AddRuns(runs, runCount, true, y);
            }
            int firstVertical = runCount;
            for (int x = 0; x < w; x++)
            {
                if (!packed || (columnsWithRun >> x * CellBits & 63) != 0) runCount = AddRuns(runs, runCount, false, x);
            }

            // Only a horizontal and a vertical run can share a cell.
            for (int v = firstVertical; v < runCount; v++)
            {
                for (int r = 0; r < firstVertical; r++)
                {
                    bool cross = runs[v].Line >= runs[r].From && runs[v].Line < runs[r].From + runs[r].Length
                              && runs[r].Line >= runs[v].From && runs[r].Line < runs[v].From + runs[v].Length;
                    if (!cross) continue;
                    int ra = Find(runs, r);
                    int rb = Find(runs, v);
                    if (ra != rb) runs[Math.Max(ra, rb)].Parent = Math.Min(ra, rb);
                }
            }

            int[] cells = k.GroupCells;
            int used = 0;
            int groupCount = 0;
            for (int root = 0; root < runCount; root++)
            {
                if (runs[root].Parent != root) continue;
                var g = new Group { First = used, Inter = -1 };
                for (int r = root; r < runCount; r++)
                {
                    if (Find(runs, r) != root) continue;
                    Run run = runs[r];
                    for (int j = run.From; j < run.From + run.Length; j++)
                    {
                        int cell = run.Horizontal ? run.Line * w + j : j * w + run.Line;
                        int at = used;
                        while (at > g.First && cells[at - 1] > cell) at--;
                        if (at > g.First && cells[at - 1] == cell)
                        {
                            if (g.Inter < 0 || cell < g.Inter) g.Inter = cell; // already there: two runs cross here
                            continue;
                        }
                        for (int m = used; m > at; m--) cells[m] = cells[m - 1];
                        cells[at] = cell;
                        used++;
                    }
                    if (run.Horizontal) g.HasH = true;
                    else g.HasV = true;
                    if (run.Length > g.MaxLen) g.MaxLen = run.Length;
                    if (run.Length == 4) g.FourHorizontal = run.Horizontal;
                }
                g.Count = used - g.First;
                g.Color = Colors[cells[g.First]];
                int slot = groupCount++;
                while (slot > 0 && cells[k.Groups[slot - 1].First] > cells[g.First])
                {
                    k.Groups[slot] = k.Groups[slot - 1];
                    slot--;
                }
                k.Groups[slot] = g;
            }
            return groupCount;
        }

        /// <summary>Adds the runs of one row or column and returns the new number of runs.</summary>
        int AddRuns(Run[] runs, int count, bool horizontal, int line)
        {
            int[] colors = Colors;
            int start = horizontal ? line * Width : line;
            int step = horizontal ? 1 : Width;
            int length = horizontal ? Width : Height;
            int from = 0;
            while (from < length)
            {
                int c = colors[start + from * step];
                int to = from + 1;
                while (to < length && colors[start + to * step] == c) to++;
                if (c >= 0 && to - from >= 3)
                {
                    runs[count] = new Run { Horizontal = horizontal, Line = line, From = from, Length = to - from, Parent = count };
                    count++;
                }
                from = to;
            }
            return count;
        }

        static int Find(Run[] runs, int r)
        {
            while (runs[r].Parent != r)
            {
                runs[r].Parent = runs[runs[r].Parent].Parent;
                r = runs[r].Parent;
            }
            return r;
        }

        static SpecialKind SpecialFor(in Group g)
        {
            if (g.MaxLen >= 5) return SpecialKind.ColorBomb;
            if (g.HasH && g.HasV) return SpecialKind.Bomb;
            if (g.MaxLen == 4) return g.FourHorizontal ? SpecialKind.RocketV : SpecialKind.RocketH;
            return SpecialKind.None;
        }

        int Anchor(Work k, in Group g, int swapA, int swapB)
        {
            int[] cells = k.GroupCells;
            if (swapA >= 0)
            {
                if (Array.IndexOf(cells, swapA, g.First, g.Count) >= 0) return swapA;
                if (Array.IndexOf(cells, swapB, g.First, g.Count) >= 0) return swapB;
            }
            if (g.Special == SpecialKind.Bomb) return g.Inter;
            // The first cell of the lowest row: the cells are ascending, so walk back from the last one.
            int best = g.First + g.Count - 1;
            int row = cells[best] / Width;
            while (best > g.First && cells[best - 1] / Width == row) best--;
            return cells[best];
        }

        void Hit(Work k, int i)
        {
            if (Kinds[i] == CellKind.Void || k.IsHit[i]) return;
            k.IsHit[i] = true;
            k.Hits[k.HitCount++] = i;
        }

        void Trigger(Work k, int i)
        {
            if (Specials[i] == SpecialKind.None || k.IsTriggered[i]) return;
            k.IsTriggered[i] = true;
            k.Queue[k.QueueCount++] = i;
        }

        /// <summary>Hits and triggers every cell of a rectangle (both ends included), cut to the board.</summary>
        void HitArea(Work k, int x0, int y0, int x1, int y1)
        {
            x0 = Math.Max(0, x0);
            x1 = Math.Min(Width - 1, x1);
            y1 = Math.Min(Height - 1, y1);
            for (int y = Math.Max(0, y0); y <= y1; y++)
            {
                for (int i = y * Width + x0; i <= y * Width + x1; i++)
                {
                    Hit(k, i);
                    Trigger(k, i);
                }
            }
        }

        void HitColor(Work k, int color)
        {
            if (color < 0) return;
            for (int i = 0; i < N; i++)
            {
                if (Colors[i] != color) continue;
                Hit(k, i);
                Trigger(k, i);
            }
        }

        int MostCommonColor(Work k)
        {
            int[] counts = k.ColorCounts;
            Array.Clear(counts, 0, counts.Length);
            for (int i = 0; i < N; i++)
            {
                int c = Colors[i];
                if (c >= 0) counts[c]++;
            }
            int best = -1;
            int bestCount = 0;
            for (int c = 0; c < NumColors; c++)
            {
                if (counts[c] > bestCount)
                {
                    best = c;
                    bestCount = counts[c];
                }
            }
            return best;
        }

        void RunTriggers(Work k, MoveResult res)
        {
            for (int head = 0; head < k.QueueCount; head++)
            {
                int cell = k.Queue[head];
                int y = cell / Width;
                int x = cell % Width;
                res.SpecialsTriggered++;
                switch (Specials[cell])
                {
                    case SpecialKind.RocketH:
                        HitArea(k, 0, y, Width - 1, y);
                        break;
                    case SpecialKind.RocketV:
                        HitArea(k, x, 0, x, Height - 1);
                        break;
                    case SpecialKind.Bomb:
                        HitArea(k, x - 1, y - 1, x + 1, y + 1);
                        break;
                    case SpecialKind.ColorBomb:
                        Hit(k, cell);
                        HitColor(k, MostCommonColor(k));
                        break;
                }
            }
        }

        /// <summary>The area of two swapped rockets or bombs, centered on cell b.</summary>
        void HitCombo(Work k, SpecialKind sa, SpecialKind sb, int b)
        {
            int y = b / Width;
            int x = b % Width;
            if (sa == SpecialKind.Bomb && sb == SpecialKind.Bomb)
            {
                HitArea(k, x - 2, y - 2, x + 2, y + 2);
                return;
            }
            int reach = sa == SpecialKind.Bomb || sb == SpecialKind.Bomb ? 1 : 0;
            HitArea(k, 0, y - reach, Width - 1, y + reach);
            HitArea(k, x - reach, 0, x + reach, Height - 1);
        }

        /// <summary>A cell is hit at most once per wave and its hit does not depend on other cells,
        /// so the index order of docs/RULES.md §6 gives the same result as the order of the list.</summary>
        void ApplyHits(Work k, MoveResult res)
        {
            for (int h = 0; h < k.HitCount; h++)
            {
                int i = k.Hits[h];
                CellKind kind = Kinds[i];
                if (kind == CellKind.Box || kind == CellKind.Stone)
                {
                    res.ObstacleHits++;
                    Hp[i]--;
                    if (Hp[i] <= 0)
                    {
                        if (kind == CellKind.Box) BoxesDestroyed++;
                        else StonesDestroyed++;
                        Kinds[i] = CellKind.Empty;
                        Hp[i] = 0;
                    }
                }
                else
                {
                    if (kind == CellKind.Tile)
                    {
                        int col = Colors[i];
                        if (col >= 0) Cleared[col]++;
                        Kinds[i] = CellKind.Empty;
                        Colors[i] = -1;
                        Specials[i] = SpecialKind.None;
                        res.TilesCleared++;
                    }
                    if (Ice[i] > 0)
                    {
                        Ice[i]--;
                        if (Ice[i] == 0) IceCleared++;
                    }
                }
            }
        }

        void HitObstacle(Work k, int i)
        {
            if (Kinds[i] == CellKind.Box || Kinds[i] == CellKind.Stone) Hit(k, i);
        }

        void Wave(Work k, int groupCount, int swapA, int swapB, MoveResult res)
        {
            int w = Width;
            Group[] groups = k.Groups;
            int[] cells = k.GroupCells;
            k.StartWave();
            for (int gi = 0; gi < groupCount; gi++)
            {
                ref Group g = ref groups[gi];
                g.Special = SpecialFor(g);
                g.Anchor = g.Special != SpecialKind.None ? Anchor(k, g, swapA, swapB) : -1;
                for (int c = g.First; c < g.First + g.Count; c++)
                {
                    Hit(k, cells[c]);
                    Trigger(k, cells[c]);
                }
            }
            RunTriggers(k, res);
            for (int gi = 0; gi < groupCount; gi++)
            {
                for (int c = groups[gi].First; c < groups[gi].First + groups[gi].Count; c++)
                {
                    int cell = cells[c];
                    int x = cell % w;
                    if (cell >= w) HitObstacle(k, cell - w);
                    if (x > 0) HitObstacle(k, cell - 1);
                    if (x < w - 1) HitObstacle(k, cell + 1);
                    if (cell + w < N) HitObstacle(k, cell + w);
                }
            }
            ApplyHits(k, res);
            for (int gi = 0; gi < groupCount; gi++)
            {
                SpecialKind special = groups[gi].Special;
                if (special == SpecialKind.None) continue;
                int a = groups[gi].Anchor;
                Kinds[a] = CellKind.Tile;
                Colors[a] = special == SpecialKind.ColorBomb ? -1 : groups[gi].Color;
                Specials[a] = special;
                res.SpecialsCreated++;
            }
            GravityRefill();
            res.Waves++;
            Report(k, groupCount, res);
        }

        void Activation(Work k, int a, int b, MoveResult res)
        {
            k.StartWave();
            SpecialKind sa = Specials[a];
            SpecialKind sb = Specials[b];
            if (sa != SpecialKind.None && sb != SpecialKind.None)
            {
                if (sa == SpecialKind.ColorBomb && sb == SpecialKind.ColorBomb)
                {
                    k.IsTriggered[a] = true;
                    k.IsTriggered[b] = true;
                    res.SpecialsTriggered += 2;
                    HitArea(k, 0, 0, Width - 1, Height - 1);
                }
                else if (sa == SpecialKind.ColorBomb || sb == SpecialKind.ColorBomb)
                {
                    int cb = sa == SpecialKind.ColorBomb ? a : b;
                    int other = cb == a ? b : a;
                    int color = Colors[other];
                    SpecialKind copy = Specials[other];
                    k.IsTriggered[cb] = true;
                    res.SpecialsTriggered++;
                    Hit(k, cb);
                    Trigger(k, other);
                    for (int i = 0; i < N; i++)
                    {
                        if (i == a || i == b || Colors[i] != color) continue;
                        if (Specials[i] == SpecialKind.None) Specials[i] = copy;
                        Trigger(k, i);
                    }
                }
                else
                {
                    k.IsTriggered[a] = true;
                    k.IsTriggered[b] = true;
                    res.SpecialsTriggered += 2;
                    Hit(k, a);
                    Hit(k, b);
                    HitCombo(k, sa, sb, b);
                }
            }
            else
            {
                int specialCell = sa != SpecialKind.None ? a : b;
                int other = specialCell == a ? b : a;
                int tc = Colors[a];
                Colors[a] = Colors[b];
                Colors[b] = tc;
                Specials[a] = sb;
                Specials[b] = sa;
                if (Specials[other] == SpecialKind.ColorBomb)
                {
                    k.IsTriggered[other] = true;
                    res.SpecialsTriggered++;
                    Hit(k, other);
                    HitColor(k, Colors[specialCell]);
                }
                else
                {
                    Trigger(k, other);
                }
            }
            RunTriggers(k, res);
            ApplyHits(k, res);
            GravityRefill();
            res.Waves++;
            Report(k, 0, res);
        }

        void Report(Work k, int groupCount, MoveResult res)
        {
            if (WaveListener == null) return;
            var hits = new int[k.HitCount];
            Array.Copy(k.Hits, hits, hits.Length);
            Array.Sort(hits);
            var created = new List<int>();
            for (int gi = 0; gi < groupCount; gi++)
            {
                if (k.Groups[gi].Special != SpecialKind.None) created.Add(k.Groups[gi].Anchor);
            }
            WaveListener(new WaveEvent
            {
                Index = res.Waves - 1,
                Hits = hits,
                Created = created.ToArray(),
                Board = Snapshot()
            });
        }

        // ----------------------------------------------------- gravity and refill

        void GravityRefill()
        {
            CellKind[] kinds = Kinds;
            int[] colors = Colors;
            SpecialKind[] specials = Specials;
            int w = Width;
            for (int x = 0; x < w; x++)
            {
                // Walk up the column. Every cell between 'free' and i is empty or void; the next
                // tile drops to 'free'.
                int free = N - w + x;
                for (int i = free; i >= 0; i -= w)
                {
                    CellKind kind = kinds[i];
                    if (kind == CellKind.Tile)
                    {
                        while (kinds[free] == CellKind.Void) free -= w;
                        if (free != i)
                        {
                            kinds[free] = CellKind.Tile;
                            colors[free] = colors[i];
                            specials[free] = specials[i];
                            kinds[i] = CellKind.Empty;
                            colors[i] = -1;
                            specials[i] = SpecialKind.None;
                        }
                        free -= w;
                    }
                    else if (kind == CellKind.Box || kind == CellKind.Stone)
                    {
                        free = i - w; // nothing falls through a blocker
                    }
                }
                // What is left above the first blocker is refilled, from the lowest cell up.
                for (int i = free; i >= 0; i -= w)
                {
                    if (kinds[i] == CellKind.Void) continue;
                    kinds[i] = CellKind.Tile;
                    colors[i] = Rng.NextInt(NumColors);
                    specials[i] = SpecialKind.None;
                }
            }
        }

        // ------------------------------------------------------------ generation

        void FillNoMatch(List<int> positions)
        {
            int w = Width;
            foreach (int i in positions)
            {
                int x = i % w;
                int c;
                while (true)
                {
                    c = Rng.NextInt(NumColors);
                    if (x >= 2 && Colors[i - 1] == c && Colors[i - 2] == c) continue;
                    if (i >= 2 * w && Colors[i - w] == c && Colors[i - 2 * w] == c) continue;
                    break;
                }
                Colors[i] = c;
            }
        }

        void EnsurePlayable()
        {
            if (HasValidMove()) return;
            Shuffles++;
            var positions = new List<int>();
            for (int i = 0; i < N; i++)
            {
                if (Kinds[i] == CellKind.Tile && Specials[i] == SpecialKind.None) positions.Add(i);
            }
            for (int attempt = 0; attempt < MaxShuffleAttempts; attempt++)
            {
                foreach (int p in positions) Colors[p] = -1;
                FillNoMatch(positions);
                if (!HasAnyMatch() && HasValidMove()) return;
            }
            Status = GameStatus.Stuck;
        }
    }
}
