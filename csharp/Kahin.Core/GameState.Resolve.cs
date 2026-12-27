using System;
using System.Collections.Generic;

namespace Kahin.Core
{
    // Move resolution: matching, specials, hits, gravity, refill, shuffle (docs/RULES.md §4-9).
    public sealed partial class GameState
    {
        sealed class Run
        {
            public int[] Cells;
            public bool Horizontal;
        }

        sealed class Group
        {
            public List<int> Cells;
            public List<int> Inter;
            public int Color;
            public bool HasH;
            public bool HasV;
            public bool FourHorizontal;
            public int MaxLen;
        }

        void Cascade(int swapA, int swapB, MoveResult res)
        {
            bool first = true;
            while (true)
            {
                List<Group> groups = FindGroups();
                if (groups.Count == 0) return;
                bool useSwap = first && swapA >= 0;
                Wave(groups, useSwap ? swapA : -1, useSwap ? swapB : -1, res);
                first = false;
                if (res.Waves > MaxWavesPerMove) throw new InvalidOperationException("cascade did not settle");
            }
        }

        List<Group> FindGroups()
        {
            int w = Width;
            int h = Height;
            var runs = new List<Run>();
            for (int y = 0; y < h; y++)
            {
                int row = y * w;
                int x = 0;
                while (x < w)
                {
                    int c = Colors[row + x];
                    if (c < 0)
                    {
                        x++;
                        continue;
                    }
                    int x2 = x + 1;
                    while (x2 < w && Colors[row + x2] == c) x2++;
                    if (x2 - x >= 3)
                    {
                        var cells = new int[x2 - x];
                        for (int k = x; k < x2; k++) cells[k - x] = row + k;
                        runs.Add(new Run { Cells = cells, Horizontal = true });
                    }
                    x = x2;
                }
            }
            for (int x = 0; x < w; x++)
            {
                int y = 0;
                while (y < h)
                {
                    int c = Colors[y * w + x];
                    if (c < 0)
                    {
                        y++;
                        continue;
                    }
                    int y2 = y + 1;
                    while (y2 < h && Colors[y2 * w + x] == c) y2++;
                    if (y2 - y >= 3)
                    {
                        var cells = new int[y2 - y];
                        for (int k = y; k < y2; k++) cells[k - y] = k * w + x;
                        runs.Add(new Run { Cells = cells, Horizontal = false });
                    }
                    y = y2;
                }
            }
            var groups = new List<Group>();
            if (runs.Count == 0) return groups;

            int[] parent = new int[runs.Count];
            for (int r = 0; r < parent.Length; r++) parent[r] = r;
            int[] owner = new int[N];
            for (int i = 0; i < N; i++) owner[i] = -1;
            for (int r = 0; r < runs.Count; r++)
            {
                foreach (int cell in runs[r].Cells)
                {
                    int o = owner[cell];
                    if (o < 0)
                    {
                        owner[cell] = r;
                    }
                    else
                    {
                        int ra = Find(parent, o);
                        int rb = Find(parent, r);
                        if (ra != rb) parent[Math.Max(ra, rb)] = Math.Min(ra, rb);
                    }
                }
            }

            var byRoot = new Dictionary<int, List<int>>();
            var rootOrder = new List<int>();
            for (int r = 0; r < runs.Count; r++)
            {
                int root = Find(parent, r);
                List<int> ids;
                if (!byRoot.TryGetValue(root, out ids))
                {
                    ids = new List<int>();
                    byRoot[root] = ids;
                    rootOrder.Add(root);
                }
                ids.Add(r);
            }

            foreach (int root in rootOrder)
            {
                var g = new Group();
                var cellSet = new HashSet<int>();
                var hCells = new HashSet<int>();
                var vCells = new HashSet<int>();
                foreach (int r in byRoot[root])
                {
                    Run run = runs[r];
                    foreach (int cell in run.Cells)
                    {
                        cellSet.Add(cell);
                        if (run.Horizontal) hCells.Add(cell);
                        else vCells.Add(cell);
                    }
                    if (run.Horizontal) g.HasH = true;
                    else g.HasV = true;
                    if (run.Cells.Length > g.MaxLen) g.MaxLen = run.Cells.Length;
                    if (run.Cells.Length == 4) g.FourHorizontal = run.Horizontal;
                }
                g.Cells = new List<int>(cellSet);
                g.Cells.Sort();
                g.Inter = new List<int>();
                foreach (int cell in hCells)
                {
                    if (vCells.Contains(cell)) g.Inter.Add(cell);
                }
                g.Inter.Sort();
                g.Color = Colors[g.Cells[0]];
                groups.Add(g);
            }
            groups.Sort((p, q) => p.Cells[0].CompareTo(q.Cells[0]));
            return groups;
        }

        static int Find(int[] parent, int r)
        {
            while (parent[r] != r)
            {
                parent[r] = parent[parent[r]];
                r = parent[r];
            }
            return r;
        }

        static SpecialKind SpecialFor(Group g)
        {
            if (g.MaxLen >= 5) return SpecialKind.ColorBomb;
            if (g.HasH && g.HasV) return SpecialKind.Bomb;
            if (g.MaxLen == 4) return g.FourHorizontal ? SpecialKind.RocketV : SpecialKind.RocketH;
            return SpecialKind.None;
        }

        int Anchor(Group g, SpecialKind special, int swapA, int swapB)
        {
            if (swapA >= 0)
            {
                if (g.Cells.Contains(swapA)) return swapA;
                if (g.Cells.Contains(swapB)) return swapB;
            }
            if (special == SpecialKind.Bomb) return g.Inter[0];
            int best = g.Cells[0];
            int by = best / Width;
            int bx = best % Width;
            foreach (int c in g.Cells)
            {
                int y = c / Width;
                int x = c % Width;
                if (y > by || (y == by && x < bx))
                {
                    best = c;
                    by = y;
                    bx = x;
                }
            }
            return best;
        }

        void Hit(int i, bool[] hitMark, List<int> hitList)
        {
            if (Kinds[i] == CellKind.Void || hitMark[i]) return;
            hitMark[i] = true;
            hitList.Add(i);
        }

        void Trigger(int i, bool[] triggered, Queue<int> queue)
        {
            if (Kinds[i] == CellKind.Tile && Specials[i] != SpecialKind.None && !triggered[i])
            {
                triggered[i] = true;
                queue.Enqueue(i);
            }
        }

        int MostCommonColor()
        {
            var counts = new int[NumColors];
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

        List<int> Area(int cell)
        {
            var cells = new List<int>();
            int w = Width;
            int h = Height;
            int y = cell / w;
            int x = cell % w;
            switch (Specials[cell])
            {
                case SpecialKind.RocketH:
                    for (int k = y * w; k < y * w + w; k++) cells.Add(k);
                    break;
                case SpecialKind.RocketV:
                    for (int k = x; k < N; k += w) cells.Add(k);
                    break;
                case SpecialKind.Bomb:
                    for (int yy = Math.Max(0, y - 1); yy < Math.Min(h, y + 2); yy++)
                    {
                        for (int xx = Math.Max(0, x - 1); xx < Math.Min(w, x + 2); xx++) cells.Add(yy * w + xx);
                    }
                    break;
                case SpecialKind.ColorBomb:
                    {
                        int col = MostCommonColor();
                        cells.Add(cell);
                        if (col >= 0)
                        {
                            for (int i = 0; i < N; i++)
                            {
                                if (Colors[i] == col) cells.Add(i);
                            }
                        }
                        break;
                    }
            }
            return cells;
        }

        List<int> ComboArea(SpecialKind sa, SpecialKind sb, int b)
        {
            int w = Width;
            int h = Height;
            int y = b / w;
            int x = b % w;
            var cells = new List<int>();
            if (sa == SpecialKind.Bomb && sb == SpecialKind.Bomb)
            {
                for (int yy = Math.Max(0, y - 2); yy < Math.Min(h, y + 3); yy++)
                {
                    for (int xx = Math.Max(0, x - 2); xx < Math.Min(w, x + 3); xx++) cells.Add(yy * w + xx);
                }
                return cells;
            }
            bool bothRockets = sa != SpecialKind.Bomb && sb != SpecialKind.Bomb;
            int r0 = bothRockets ? y : Math.Max(0, y - 1);
            int r1 = bothRockets ? y : Math.Min(h - 1, y + 1);
            int c0 = bothRockets ? x : Math.Max(0, x - 1);
            int c1 = bothRockets ? x : Math.Min(w - 1, x + 1);
            for (int r = r0; r <= r1; r++)
            {
                for (int k = r * w; k < r * w + w; k++) cells.Add(k);
            }
            for (int c = c0; c <= c1; c++)
            {
                for (int k = c; k < N; k += w) cells.Add(k);
            }
            return cells;
        }

        void RunTriggers(Queue<int> queue, bool[] triggered, bool[] hitMark, List<int> hitList, MoveResult res)
        {
            while (queue.Count > 0)
            {
                int c = queue.Dequeue();
                res.SpecialsTriggered++;
                foreach (int e in Area(c))
                {
                    Hit(e, hitMark, hitList);
                    Trigger(e, triggered, queue);
                }
            }
        }

        void ApplyHits(List<int> hitList, List<int> adjList, MoveResult res)
        {
            var cells = new List<int>(hitList.Count + adjList.Count);
            cells.AddRange(hitList);
            cells.AddRange(adjList);
            cells.Sort();
            foreach (int i in cells)
            {
                CellKind k = Kinds[i];
                if (k == CellKind.Box || k == CellKind.Stone)
                {
                    res.ObstacleHits++;
                    Hp[i]--;
                    if (Hp[i] <= 0)
                    {
                        if (k == CellKind.Box) BoxesDestroyed++;
                        else StonesDestroyed++;
                        Kinds[i] = CellKind.Empty;
                        Hp[i] = 0;
                    }
                }
                else
                {
                    if (k == CellKind.Tile)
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

        void AddAdjacent(int nb, bool[] hitMark, bool[] adjMark, List<int> adjList)
        {
            CellKind k = Kinds[nb];
            if ((k == CellKind.Box || k == CellKind.Stone) && !hitMark[nb] && !adjMark[nb])
            {
                adjMark[nb] = true;
                adjList.Add(nb);
            }
        }

        void Wave(List<Group> groups, int swapA, int swapB, MoveResult res)
        {
            int w = Width;
            int h = Height;
            var plans = new SpecialKind[groups.Count];
            var anchors = new int[groups.Count];
            for (int gi = 0; gi < groups.Count; gi++)
            {
                plans[gi] = SpecialFor(groups[gi]);
                anchors[gi] = plans[gi] != SpecialKind.None ? Anchor(groups[gi], plans[gi], swapA, swapB) : -1;
            }
            var hitMark = new bool[N];
            var hitList = new List<int>();
            var triggered = new bool[N];
            var queue = new Queue<int>();
            foreach (Group g in groups)
            {
                foreach (int c in g.Cells)
                {
                    Hit(c, hitMark, hitList);
                    Trigger(c, triggered, queue);
                }
            }
            RunTriggers(queue, triggered, hitMark, hitList, res);
            var adjMark = new bool[N];
            var adjList = new List<int>();
            foreach (Group g in groups)
            {
                foreach (int c in g.Cells)
                {
                    int y = c / w;
                    int x = c % w;
                    if (y > 0) AddAdjacent(c - w, hitMark, adjMark, adjList);
                    if (x > 0) AddAdjacent(c - 1, hitMark, adjMark, adjList);
                    if (x < w - 1) AddAdjacent(c + 1, hitMark, adjMark, adjList);
                    if (y < h - 1) AddAdjacent(c + w, hitMark, adjMark, adjList);
                }
            }
            ApplyHits(hitList, adjList, res);
            var created = new List<int>();
            for (int gi = 0; gi < groups.Count; gi++)
            {
                if (plans[gi] == SpecialKind.None) continue;
                int a = anchors[gi];
                Kinds[a] = CellKind.Tile;
                Colors[a] = plans[gi] == SpecialKind.ColorBomb ? -1 : groups[gi].Color;
                Specials[a] = plans[gi];
                res.SpecialsCreated++;
                created.Add(a);
            }
            GravityRefill();
            res.Waves++;
            Report(res, hitList, adjList, created);
        }

        void Activation(int a, int b, MoveResult res)
        {
            var hitMark = new bool[N];
            var hitList = new List<int>();
            var triggered = new bool[N];
            var queue = new Queue<int>();
            SpecialKind sa = Specials[a];
            SpecialKind sb = Specials[b];
            if (sa != SpecialKind.None && sb != SpecialKind.None)
            {
                if (sa == SpecialKind.ColorBomb && sb == SpecialKind.ColorBomb)
                {
                    triggered[a] = true;
                    triggered[b] = true;
                    res.SpecialsTriggered += 2;
                    for (int i = 0; i < N; i++)
                    {
                        Hit(i, hitMark, hitList);
                        Trigger(i, triggered, queue);
                    }
                }
                else if (sa == SpecialKind.ColorBomb || sb == SpecialKind.ColorBomb)
                {
                    int cb = sa == SpecialKind.ColorBomb ? a : b;
                    int other = cb == a ? b : a;
                    int color = Colors[other];
                    SpecialKind copy = Specials[other];
                    triggered[cb] = true;
                    res.SpecialsTriggered++;
                    Hit(cb, hitMark, hitList);
                    triggered[other] = true;
                    queue.Enqueue(other);
                    for (int i = 0; i < N; i++)
                    {
                        if (i == a || i == b) continue;
                        if (Kinds[i] == CellKind.Tile && Colors[i] == color)
                        {
                            if (Specials[i] == SpecialKind.None) Specials[i] = copy;
                            if (!triggered[i])
                            {
                                triggered[i] = true;
                                queue.Enqueue(i);
                            }
                        }
                    }
                }
                else
                {
                    triggered[a] = true;
                    triggered[b] = true;
                    res.SpecialsTriggered += 2;
                    Hit(a, hitMark, hitList);
                    Hit(b, hitMark, hitList);
                    foreach (int e in ComboArea(sa, sb, b))
                    {
                        Hit(e, hitMark, hitList);
                        Trigger(e, triggered, queue);
                    }
                }
            }
            else
            {
                int specialCell = sa != SpecialKind.None ? a : b;
                int other = specialCell == a ? b : a;
                int tc = Colors[a];
                Colors[a] = Colors[b];
                Colors[b] = tc;
                SpecialKind ts = Specials[a];
                Specials[a] = Specials[b];
                Specials[b] = ts;
                if (Specials[other] == SpecialKind.ColorBomb)
                {
                    int color = Colors[specialCell];
                    triggered[other] = true;
                    res.SpecialsTriggered++;
                    Hit(other, hitMark, hitList);
                    for (int i = 0; i < N; i++)
                    {
                        if (Colors[i] == color)
                        {
                            Hit(i, hitMark, hitList);
                            Trigger(i, triggered, queue);
                        }
                    }
                }
                else
                {
                    triggered[other] = true;
                    queue.Enqueue(other);
                }
            }
            RunTriggers(queue, triggered, hitMark, hitList, res);
            var noAdjacent = new List<int>();
            ApplyHits(hitList, noAdjacent, res);
            GravityRefill();
            res.Waves++;
            Report(res, hitList, noAdjacent, new List<int>());
        }

        void Report(MoveResult res, List<int> hitList, List<int> adjList, List<int> created)
        {
            if (WaveListener == null) return;
            var hits = new List<int>(hitList);
            hits.AddRange(adjList);
            hits.Sort();
            WaveListener(new WaveEvent
            {
                Index = res.Waves - 1,
                Hits = hits.ToArray(),
                Created = created.ToArray(),
                Board = Snapshot()
            });
        }

        // ----------------------------------------------------- gravity and refill

        void GravityRefill()
        {
            int w = Width;
            int h = Height;
            var seg = new List<int>(h);
            for (int x = 0; x < w; x++)
            {
                seg.Clear();
                bool top = true;
                for (int y = 0; y < h; y++)
                {
                    int i = y * w + x;
                    CellKind k = Kinds[i];
                    if (k == CellKind.Box || k == CellKind.Stone)
                    {
                        Settle(seg, top);
                        seg.Clear();
                        top = false;
                    }
                    else if (k != CellKind.Void)
                    {
                        seg.Add(i);
                    }
                }
                Settle(seg, top);
            }
        }

        void Settle(List<int> seg, bool refill)
        {
            if (seg.Count == 0) return;
            int tileCount = 0;
            foreach (int i in seg)
            {
                if (Kinds[i] == CellKind.Tile) tileCount++;
            }
            int empties = seg.Count - tileCount;
            if (empties == 0) return;
            var tileColors = new int[tileCount];
            var tileSpecials = new SpecialKind[tileCount];
            int t = 0;
            foreach (int i in seg)
            {
                if (Kinds[i] != CellKind.Tile) continue;
                tileColors[t] = Colors[i];
                tileSpecials[t] = Specials[i];
                t++;
            }
            for (int k = 0; k < seg.Count; k++)
            {
                int cell = seg[k];
                if (k < empties)
                {
                    Kinds[cell] = CellKind.Empty;
                    Colors[cell] = -1;
                    Specials[cell] = SpecialKind.None;
                }
                else
                {
                    Kinds[cell] = CellKind.Tile;
                    Colors[cell] = tileColors[k - empties];
                    Specials[cell] = tileSpecials[k - empties];
                }
            }
            if (!refill) return;
            for (int k = empties - 1; k >= 0; k--)
            {
                int cell = seg[k];
                Kinds[cell] = CellKind.Tile;
                Colors[cell] = Rng.NextInt(NumColors);
                Specials[cell] = SpecialKind.None;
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
            for (int attempt = 0; attempt < MaxShuffleAttempts; attempt++)
            {
                var positions = new List<int>();
                for (int i = 0; i < N; i++)
                {
                    if (Kinds[i] == CellKind.Tile && Specials[i] == SpecialKind.None) positions.Add(i);
                }
                foreach (int p in positions) Colors[p] = -1;
                FillNoMatch(positions);
                if (!HasAnyMatch() && HasValidMove()) return;
            }
            Status = GameStatus.Stuck;
        }
    }
}
